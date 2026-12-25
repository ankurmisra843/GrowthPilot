from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.database.models import EvidenceRecord, ResearchProfile, ResearchRecord
from app.services.extraction import (
    ResearchExtractionError,
    ResearchProfileData,
    extract_research_profile,
)
from app.services.fetcher import FetchResult, ResearchFetchError
from app.services.url_normalization import (
    InvalidStoreUrlError,
    normalize_store_url,
)


class ResearchRecordNotFoundError(LookupError):
    """Raised when a research record does not exist."""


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
    ) -> None:
        self.session_factory = session_factory
        self.fetcher = fetcher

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
                )
            )
            if created is None:
                raise ResearchRecordNotFoundError(
                    "Created research record could not be reloaded"
                )
            return created, False

    def research(self, record_id: int) -> ResearchRecord:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            record.status = "pending"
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
            session.commit()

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

    def list_records(self) -> list[ResearchRecord]:
        with self.session_factory() as session:
            records = session.scalars(
                select(ResearchRecord)
                .order_by(ResearchRecord.updated_at.desc())
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                )
            ).all()
            return list(records)

    def get_record(self, record_id: int) -> ResearchRecord:
        with self.session_factory() as session:
            return self._get_record(session, record_id)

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
            session.commit()
            reloaded = session.scalar(
                select(ResearchRecord)
                .where(ResearchRecord.id == record.id)
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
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
            for item in extracted.evidence:
                session.add(
                    EvidenceRecord(
                        research_record_id=record.id,
                        field_name=item.field_name,
                        observed_value=item.observed_value,
                        source_url=item.source_url,
                        extraction_method=item.extraction_method,
                        confidence=item.confidence,
                    )
                )

            record.status = "complete"
            if extracted.store_name:
                record.name = extracted.store_name
            session.commit()
            session.expire_all()
            reloaded = session.scalar(
                select(ResearchRecord)
                .where(ResearchRecord.id == record.id)
                .options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.evidence),
                )
            )
            if reloaded is None:
                raise ResearchRecordNotFoundError(
                    "Researched record could not be reloaded"
                )
            return reloaded
