from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.database.models import (
    EvidenceRecord,
    LeadScore,
    OpportunityIndicator,
    OpportunityReport,
    ResearchHistory,
    ResearchProfile,
    ResearchRecord,
)
from app.services.enrichment import analyze_opportunities
from app.services.extraction import (
    ResearchExtractionError,
    ResearchProfileData,
    extract_research_profile,
)
from app.services.fetcher import FetchResult, ResearchFetchError
from app.services.scoring import LeadScoringService, ScoringWeights
from app.services.url_normalization import (
    InvalidStoreUrlError,
    normalize_store_url,
)


class ResearchRecordNotFoundError(LookupError):
    """Raised when a research record does not exist."""


class ResearchNotCompleteError(RuntimeError):
    """Raised when opportunity analysis has no complete profile."""


@dataclass(frozen=True)
class Fetcher:
    """Protocol-like base for public page fetching."""

    def fetch(self, url: str) -> FetchResult:
        raise NotImplementedError


@dataclass(frozen=True)
class ImportResult:
    created: int
    duplicates: int
    failed: int
    records: list[ResearchRecord]
    errors: list[dict[str, str]]


class ResearchService:
    """Create, research, retry, and retrieve ecommerce prospects."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        fetcher: Fetcher,
        scoring_service: LeadScoringService | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.fetcher = fetcher
        self.scoring_service = scoring_service or LeadScoringService(
            session_factory,
            ScoringWeights(),
        )

    def create(
        self,
        url: str,
        name: str | None = None,
    ) -> tuple[ResearchRecord, bool]:
        normalized = normalize_store_url(url)
        with self.session_factory() as session:
            record = session.scalar(
                select(ResearchRecord)
                .where(ResearchRecord.canonical_domain == normalized.domain)
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                    selectinload(ResearchRecord.opportunity_indicators),
                    selectinload(ResearchRecord.opportunity_report),
                    selectinload(ResearchRecord.lead_score).selectinload(
                        LeadScore.components
                    ),
                    selectinload(ResearchRecord.history),
                    selectinload(ResearchRecord.notes),
                )
            )
            if record:
                return record, True

            record = ResearchRecord(
                canonical_domain=normalized.domain,
                name=name.strip() if name and name.strip() else None,
                status="pending",
            )
            session.add(record)
            session.commit()
            created = session.scalar(
                select(ResearchRecord)
                .where(ResearchRecord.id == record.id)
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                    selectinload(ResearchRecord.opportunity_indicators),
                    selectinload(ResearchRecord.opportunity_report),
                    selectinload(ResearchRecord.lead_score).selectinload(
                        LeadScore.components
                    ),
                    selectinload(ResearchRecord.history),
                    selectinload(ResearchRecord.notes),
                )
            )
            if created is None:
                raise ResearchRecordNotFoundError(
                    "Created research record could not be reloaded"
                )
            record_id = created.id

        self.scoring_service.score_record(record_id)
        return self.get_record(record_id), False

    def research(self, record_id: int) -> ResearchRecord:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            record.status = "pending"
            session.execute(
                delete(OpportunityIndicator).where(
                    OpportunityIndicator.research_record_id == record.id
                )
            )
            session.execute(
                delete(OpportunityReport).where(
                    OpportunityReport.research_record_id == record.id
                )
            )
            profile = record.profile
            if profile is None:
                profile = ResearchProfile(
                    research_record_id=record.id,
                    website_url=f"https://{record.canonical_domain}",
                    canonical_domain=record.canonical_domain,
                    research_status="pending",
                )
                session.add(profile)
            profile.research_status = "pending"
            profile.error_message = None
            profile.last_researched_at = datetime.now(UTC)
            session.add(
                ResearchHistory(
                    research_record_id=record.id,
                    action="research_started",
                    details="Public website research was started.",
                )
            )
            session.commit()
        self.scoring_service.score_record(record.id)

        try:
            fetched = self.fetcher.fetch(f"https://{record.canonical_domain}")
            extracted = extract_research_profile(
                fetched.html,
                fetched.url,
                record.canonical_domain,
            )
        except (ResearchFetchError, ResearchExtractionError) as exc:
            return self._mark_failed(record.id, str(exc))

        return self._persist_profile(record.id, extracted)

    def list_records(
        self,
        *,
        min_score: int | None = None,
        qualification_status: str = "all",
        sort_score: str = "none",
        search: str | None = None,
        platform: str | None = None,
        country: str | None = None,
        category: str | None = None,
        research_status: str = "all",
        sort_date: str = "discovery_desc",
    ) -> list[ResearchRecord]:
        with self.session_factory() as session:
            records = session.scalars(
                select(ResearchRecord)
                .order_by(ResearchRecord.updated_at.desc())
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                    selectinload(ResearchRecord.opportunity_indicators),
                    selectinload(ResearchRecord.opportunity_report),
                    selectinload(ResearchRecord.lead_score).selectinload(
                        LeadScore.components
                    ),
                    selectinload(ResearchRecord.history),
                    selectinload(ResearchRecord.notes),
                )
            ).all()
            filtered = list(records)
            if search:
                needle = search.casefold()
                filtered = [
                    record
                    for record in filtered
                    if needle in record.canonical_domain.casefold()
                    or (record.name is not None and needle in record.name.casefold())
                    or (
                        record.profile is not None
                        and record.profile.store_name is not None
                        and needle in record.profile.store_name.casefold()
                    )
                ]
            if platform and platform != "all":
                filtered = [
                    record
                    for record in filtered
                    if record.profile is not None
                    and record.profile.platform.casefold() == platform.casefold()
                ]
            if country and country != "all":
                filtered = [
                    record
                    for record in filtered
                    if record.profile is not None
                    and record.profile.market is not None
                    and country.casefold() in record.profile.market.casefold()
                ]
            if category and category != "all":
                filtered = [
                    record
                    for record in filtered
                    if record.profile is not None
                    and any(
                        item.casefold() == category.casefold()
                        for item in record.profile.product_categories
                    )
                ]
            if research_status != "all":
                filtered = [
                    record for record in filtered if record.status == research_status
                ]
            if qualification_status != "all":
                filtered = [
                    record
                    for record in filtered
                    if (
                        record.lead_score.status
                        if record.lead_score is not None
                        else "insufficient_research"
                    )
                    == qualification_status
                ]
            if min_score is not None:
                filtered = [
                    record
                    for record in filtered
                    if record.lead_score is not None
                    and record.lead_score.status == "scored"
                    and record.lead_score.final_score is not None
                    and record.lead_score.final_score >= min_score
                ]
            if sort_score != "none":
                scored = [
                    record
                    for record in filtered
                    if record.lead_score is not None
                    and record.lead_score.status == "scored"
                    and record.lead_score.final_score is not None
                ]
                insufficient = [
                    record
                    for record in filtered
                    if record.lead_score is None or record.lead_score.status != "scored"
                ]
                scored.sort(
                    key=lambda record: record.lead_score.final_score,
                    reverse=sort_score == "desc",
                )
                return scored + insufficient
            if sort_date == "discovery_asc":
                filtered.sort(key=lambda record: record.created_at)
            elif sort_date == "research_desc":
                filtered.sort(
                    key=lambda record: (
                        record.profile.last_researched_at
                        if record.profile is not None
                        else datetime.min.replace(tzinfo=UTC)
                    ),
                    reverse=True,
                )
            elif sort_date == "research_asc":
                filtered.sort(
                    key=lambda record: (
                        record.profile.last_researched_at
                        if record.profile is not None
                        else datetime.max.replace(tzinfo=UTC)
                    )
                )
            else:
                filtered.sort(key=lambda record: record.created_at, reverse=True)
            return filtered

    def get_record(self, record_id: int) -> ResearchRecord:
        with self.session_factory() as session:
            return self._get_record(session, record_id)

    def enrich(self, record_id: int) -> ResearchRecord:
        """Rebuild deterministic opportunity analysis from persisted evidence."""

        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            if record.profile is None or record.status != "complete":
                raise ResearchNotCompleteError(
                    "A complete research profile is required for enrichment"
                )
            profile = record.profile
            evidence = list(record.evidence)
            self._replace_opportunity_analysis(
                session,
                record.id,
                profile,
                evidence,
            )
            session.commit()
            session.expire_all()
            self.scoring_service.score_record(record.id)
            reloaded = session.scalar(
                select(ResearchRecord)
                .where(ResearchRecord.id == record.id)
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                    selectinload(ResearchRecord.opportunity_indicators),
                    selectinload(ResearchRecord.opportunity_report),
                    selectinload(ResearchRecord.lead_score).selectinload(
                        LeadScore.components
                    ),
                    selectinload(ResearchRecord.history),
                    selectinload(ResearchRecord.notes),
                )
            )
            if reloaded is None:
                raise ResearchRecordNotFoundError(
                    "Enriched record could not be reloaded"
                )
            return reloaded

    def import_prospects(
        self,
        prospects: list[tuple[str, str | None, bool]],
    ) -> ImportResult:
        created = 0
        duplicates = 0
        failed = 0
        records: list[ResearchRecord] = []
        errors: list[dict[str, str]] = []

        for url, name, research_now in prospects:
            try:
                record, duplicate = self.create(url, name)
            except InvalidStoreUrlError as exc:
                errors.append({"url": url, "error": str(exc)})
                continue

            if duplicate:
                duplicates += 1
            else:
                created += 1

            if research_now and not duplicate:
                record = self.research(record.id)
                if record.status == "failed":
                    failed += 1
            records.append(record)

        return ImportResult(
            created=created,
            duplicates=duplicates,
            failed=failed,
            records=records,
            errors=errors,
        )

    def _get_record(
        self,
        session: Session,
        record_id: int,
    ) -> ResearchRecord:
        record = session.scalar(
            select(ResearchRecord)
            .where(ResearchRecord.id == record_id)
            .options(
                selectinload(ResearchRecord.profile),
                selectinload(ResearchRecord.evidence),
                selectinload(ResearchRecord.opportunity_indicators),
                selectinload(ResearchRecord.opportunity_report),
                selectinload(ResearchRecord.lead_score).selectinload(
                    LeadScore.components
                ),
                selectinload(ResearchRecord.history),
                selectinload(ResearchRecord.notes),
            )
        )
        if record is None:
            raise ResearchRecordNotFoundError(
                f"Research record {record_id} does not exist"
            )
        return record

    def _mark_failed(self, record_id: int, error_message: str) -> ResearchRecord:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            record.status = "failed"
            if record.profile:
                record.profile.research_status = "failed"
                record.profile.error_message = error_message
                record.profile.last_researched_at = datetime.now(UTC)
            session.add(
                ResearchHistory(
                    research_record_id=record.id,
                    action="research_failed",
                    details=error_message,
                )
            )
            session.commit()
            reloaded = session.scalar(
                select(ResearchRecord)
                .where(ResearchRecord.id == record.id)
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                    selectinload(ResearchRecord.lead_score).selectinload(
                        LeadScore.components
                    ),
                    selectinload(ResearchRecord.history),
                    selectinload(ResearchRecord.notes),
                )
            )
            if reloaded is None:
                raise ResearchRecordNotFoundError(
                    "Failed research record could not be reloaded"
                )
            return reloaded

    def _persist_profile(
        self,
        record_id: int,
        extracted: ResearchProfileData,
    ) -> ResearchRecord:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            profile = record.profile
            if profile is None:
                profile = ResearchProfile(
                    research_record_id=record.id,
                    website_url=extracted.website_url,
                    canonical_domain=extracted.canonical_domain,
                )
                session.add(profile)

            profile.store_name = extracted.store_name
            profile.website_url = extracted.website_url
            profile.canonical_domain = extracted.canonical_domain
            profile.market = extracted.market
            profile.platform = extracted.platform
            profile.platform_confidence = extracted.platform_confidence
            profile.product_categories = extracted.product_categories
            profile.approximate_catalogue_size = extracted.approximate_catalogue_size
            profile.currency = extracted.currency
            profile.visible_pricing = extracted.visible_pricing
            profile.shipping_information = extracted.shipping_information
            profile.returns_information = extracted.returns_information
            profile.contact_page_url = extracted.contact_page_url
            profile.about_page_url = extracted.about_page_url
            profile.public_email = extracted.public_email
            profile.social_links = extracted.social_links
            profile.blog_presence = extracted.blog_presence
            profile.research_status = "complete"
            profile.error_message = None
            profile.last_researched_at = extracted.last_researched_at

            session.execute(
                delete(EvidenceRecord).where(
                    EvidenceRecord.research_record_id == record.id
                )
            )
            session.flush()
            evidence: list[EvidenceRecord] = []
            for item in extracted.evidence:
                evidence_record = EvidenceRecord(
                    research_record_id=record.id,
                    field_name=item.field_name,
                    observed_value=item.observed_value,
                    source_url=item.source_url,
                    extraction_method=item.extraction_method,
                    confidence=item.confidence,
                )
                session.add(evidence_record)
                evidence.append(evidence_record)

            session.flush()
            self._replace_opportunity_analysis(
                session,
                record.id,
                profile,
                evidence,
            )

            record.status = "complete"
            if extracted.store_name:
                record.name = extracted.store_name
            session.add(
                ResearchHistory(
                    research_record_id=record.id,
                    action="research_completed",
                    details="Public website research completed.",
                )
            )
            session.commit()
            self.scoring_service.score_record(record.id)
            session.expire_all()
            reloaded = session.scalar(
                select(ResearchRecord)
                .where(ResearchRecord.id == record.id)
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                    selectinload(ResearchRecord.opportunity_indicators),
                    selectinload(ResearchRecord.opportunity_report),
                    selectinload(ResearchRecord.lead_score).selectinload(
                        LeadScore.components
                    ),
                )
            )
            if reloaded is None:
                raise ResearchRecordNotFoundError(
                    "Researched record could not be reloaded"
                )
            return reloaded

    def _replace_opportunity_analysis(
        self,
        session: Session,
        record_id: int,
        profile: ResearchProfile,
        evidence: list[EvidenceRecord],
    ) -> None:
        session.execute(
            delete(OpportunityIndicator).where(
                OpportunityIndicator.research_record_id == record_id
            )
        )
        session.execute(
            delete(OpportunityReport).where(
                OpportunityReport.research_record_id == record_id
            )
        )
        session.flush()

        indicators, report = analyze_opportunities(profile, evidence)
        for item in indicators:
            session.add(
                OpportunityIndicator(
                    research_record_id=record_id,
                    indicator_type=item.indicator_type,
                    observation=item.observation,
                    evidence_url=item.evidence_url,
                    observed_at=item.observed_at,
                    confidence=item.confidence,
                    why_it_matters=item.why_it_matters,
                    classification=item.classification,
                )
            )
        session.add(
            OpportunityReport(
                research_record_id=record_id,
                summary=report.summary,
                verified_facts=report.verified_facts,
                reasonable_observations=report.reasonable_observations,
                ai_hypotheses=report.ai_hypotheses,
                unknown_information=report.unknown_information,
                generated_by=report.generated_by,
                generated_at=report.generated_at,
            )
        )
