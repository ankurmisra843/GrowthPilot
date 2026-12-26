from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import Settings
from app.database.models import (
    LeadScore,
    ResearchRecord,
    ScoreComponent,
)


class ScoreNotAvailableError(RuntimeError):
    """Raised when a score cannot be adjusted."""


class ScoreRecordNotFoundError(LookupError):
    """Raised when a record needed for scoring does not exist."""


@dataclass(frozen=True)
class ScoringWeights:
    confirmed_platform: int = 15
    substantial_catalogue: int = 15
    multiple_categories: int = 10
    multiple_markets: int = 10
    visible_marketing: int = 10
    business_growth: int = 15
    public_contact: int = 10
    analytics_use_case: int = 15
    substantial_catalogue_size: int = 100
    multiple_category_count: int = 3
    multiple_market_count: int = 2

    @property
    def total(self) -> int:
        return (
            self.confirmed_platform
            + self.substantial_catalogue
            + self.multiple_categories
            + self.multiple_markets
            + self.visible_marketing
            + self.business_growth
            + self.public_contact
            + self.analytics_use_case
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> "ScoringWeights":
        return cls(
            confirmed_platform=settings.score_confirmed_platform_points,
            substantial_catalogue=settings.score_substantial_catalogue_points,
            multiple_categories=settings.score_multiple_categories_points,
            multiple_markets=settings.score_multiple_markets_points,
            visible_marketing=settings.score_visible_marketing_points,
            business_growth=settings.score_business_growth_points,
            public_contact=settings.score_public_contact_points,
            analytics_use_case=settings.score_analytics_use_case_points,
            substantial_catalogue_size=settings.score_substantial_catalogue_size,
            multiple_category_count=settings.score_multiple_category_count,
            multiple_market_count=settings.score_multiple_market_count,
        )


@dataclass(frozen=True)
class ComponentData:
    factor: str
    points_awarded: int
    max_points: int
    qualified: bool
    explanation: str
    evidence_field: str | None
    evidence_url: str | None


class LeadScoringService:
    """Calculate and adjust transparent rule-based lead scores."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        weights: ScoringWeights,
    ) -> None:
        self.session_factory = session_factory
        self.weights = weights

    def score_record(self, record_id: int) -> LeadScore:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            existing = record.lead_score
            manual_adjustment = (
                existing.manual_adjustment if existing is not None else 0
            )
            manual_explanation = (
                existing.manual_adjustment_explanation if existing is not None else None
            )

            if record.status != "complete" or record.profile is None:
                self._replace_score(
                    session,
                    record.id,
                    status="insufficient_research",
                    base_score=0,
                    manual_adjustment=manual_adjustment,
                    manual_explanation=manual_explanation,
                    explanation=(
                        "Research is incomplete. This business cannot be "
                        "classified as a genuinely low-scoring lead."
                    ),
                    components=[],
                )
            else:
                components = self._build_components(record)
                base_score = sum(item.points_awarded for item in components)
                final_score = max(
                    0,
                    min(100, base_score + manual_adjustment),
                )
                explanation = (
                    f"Base score: {base_score}/{self.weights.total}. "
                    "Points are awarded only for observed public evidence."
                )
                if manual_adjustment:
                    explanation += (
                        f" Manual adjustment: {manual_adjustment:+d}. "
                        "The adjustment is recorded separately."
                    )
                self._replace_score(
                    session,
                    record.id,
                    status="scored",
                    base_score=base_score,
                    manual_adjustment=manual_adjustment,
                    manual_explanation=manual_explanation,
                    explanation=explanation,
                    components=components,
                    final_score=final_score,
                )

            session.commit()
            session.expire_all()
            reloaded = session.scalar(
                select(LeadScore)
                .where(LeadScore.research_record_id == record.id)
                .options(selectinload(LeadScore.components))
            )
            if reloaded is None:
                raise ScoreNotAvailableError("Calculated score could not be reloaded")
            return reloaded

    def adjust_score(
        self,
        record_id: int,
        adjustment: int,
        explanation: str,
    ) -> LeadScore:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            score = record.lead_score
            if score is None or score.status != "scored":
                raise ScoreNotAvailableError(
                    "A complete scored record is required for manual adjustment"
                )

            score.manual_adjustment = adjustment
            score.manual_adjustment_explanation = explanation.strip()
            score.final_score = max(
                0,
                min(100, score.base_score + adjustment),
            )
            score.explanation = (
                f"Base score: {score.base_score}/{self.weights.total}. "
                f"Manual adjustment: {adjustment:+d}. "
                f"Explanation: {explanation.strip()}"
            )
            score.updated_at = datetime.now(UTC)
            session.commit()
            session.expire_all()
            reloaded = session.scalar(
                select(LeadScore)
                .where(LeadScore.research_record_id == record.id)
                .options(selectinload(LeadScore.components))
            )
            if reloaded is None:
                raise ScoreNotAvailableError("Adjusted score could not be reloaded")
            return reloaded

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
                selectinload(ResearchRecord.lead_score).selectinload(
                    LeadScore.components
                ),
            )
        )
        if record is None:
            raise ScoreRecordNotFoundError(
                f"Research record {record_id} does not exist"
            )
        return record

    def _replace_score(
        self,
        session: Session,
        record_id: int,
        *,
        status: str,
        base_score: int,
        manual_adjustment: int,
        manual_explanation: str | None,
        explanation: str,
        components: list[ComponentData],
        final_score: int | None = None,
    ) -> LeadScore:
        existing = session.scalar(
            select(LeadScore).where(LeadScore.research_record_id == record_id)
        )
        if existing is not None:
            session.execute(
                delete(ScoreComponent).where(
                    ScoreComponent.lead_score_id == existing.id
                )
            )
            session.execute(delete(LeadScore).where(LeadScore.id == existing.id))
            session.flush()

        score = LeadScore(
            research_record_id=record_id,
            status=status,
            base_score=base_score,
            manual_adjustment=manual_adjustment,
            final_score=final_score,
            explanation=explanation,
            manual_adjustment_explanation=manual_explanation,
        )
        session.add(score)
        session.flush()
        for component in components:
            session.add(
                ScoreComponent(
                    lead_score_id=score.id,
                    factor=component.factor,
                    points_awarded=component.points_awarded,
                    max_points=component.max_points,
                    qualified=component.qualified,
                    explanation=component.explanation,
                    evidence_field=component.evidence_field,
                    evidence_url=component.evidence_url,
                )
            )
        return score

    def _build_components(
        self,
        record: ResearchRecord,
    ) -> list[ComponentData]:
        profile = record.profile
        if profile is None:
            return []

        evidence = {item.field_name: item for item in record.evidence}
        platform = evidence.get("platform")
        platform_confirmed = (
            profile.platform in {"Shopify", "WooCommerce"}
            and profile.platform_confidence >= 0.9
        )
        components = [
            self._component(
                "confirmed_platform",
                self.weights.confirmed_platform,
                platform_confirmed,
                (
                    f"Confirmed {profile.platform} platform with "
                    f"{profile.platform_confidence:.0%} confidence."
                    if platform_confirmed
                    else "No confirmed Shopify or WooCommerce platform "
                    "evidence was observed."
                ),
                "platform",
                platform.source_url if platform else None,
            )
        ]

        catalogue = evidence.get("approximate_catalogue_size")
        catalogue_size = profile.approximate_catalogue_size
        catalogue_qualified = (
            catalogue_size is not None
            and catalogue_size >= self.weights.substantial_catalogue_size
        )
        components.append(
            self._component(
                "substantial_catalogue",
                self.weights.substantial_catalogue,
                catalogue_qualified,
                (
                    f"Approximate catalogue size is {catalogue_size}."
                    if catalogue_qualified
                    else "No substantial public catalogue size was observed."
                ),
                "approximate_catalogue_size",
                catalogue.source_url if catalogue else None,
            )
        )

        categories_qualified = (
            len(profile.product_categories) >= self.weights.multiple_category_count
        )
        category_evidence = evidence.get("product_categories")
        components.append(
            self._component(
                "multiple_categories",
                self.weights.multiple_categories,
                categories_qualified,
                (
                    f"{len(profile.product_categories)} product categories are visible."
                    if categories_qualified
                    else "Fewer than the configured category threshold was observed."
                ),
                "product_categories",
                category_evidence.source_url if category_evidence else None,
            )
        )

        market_evidence = evidence.get("market")
        market_count = (
            len(
                {
                    item.strip()
                    for item in (
                        market_evidence.observed_value if market_evidence else ""
                    ).split(",")
                    if item.strip()
                }
            )
            if market_evidence
            else 0
        )
        markets_qualified = market_count >= self.weights.multiple_market_count
        components.append(
            self._component(
                "multiple_markets",
                self.weights.multiple_markets,
                markets_qualified,
                (
                    f"{market_count} geographical markets are visible."
                    if markets_qualified
                    else "Multiple public geographical markets were not observed."
                ),
                "market",
                market_evidence.source_url if market_evidence else None,
            )
        )

        advertising = evidence.get("advertising_activity")
        blog = evidence.get("blog_presence")
        marketing_qualified = bool(advertising) or profile.blog_presence
        marketing_evidence = advertising or blog
        components.append(
            self._component(
                "visible_marketing",
                self.weights.visible_marketing,
                marketing_qualified,
                (
                    "Public advertising or content-marketing activity is visible."
                    if marketing_qualified
                    else "No reliable visible marketing activity was observed."
                ),
                marketing_evidence.field_name if marketing_evidence else None,
                marketing_evidence.source_url if marketing_evidence else None,
            )
        )

        growth = evidence.get("growth_or_operational_challenge")
        growth_qualified = bool(growth and "growth" in growth.observed_value.casefold())
        components.append(
            self._component(
                "business_growth",
                self.weights.business_growth,
                growth_qualified,
                (
                    "Public text indicates business growth."
                    if growth_qualified
                    else "No public evidence of business growth was observed."
                ),
                "growth_or_operational_challenge",
                growth.source_url if growth else None,
            )
        )

        contact = evidence.get("public_email") or evidence.get("contact_page_url")
        contact_qualified = bool(profile.public_email or profile.contact_page_url)
        components.append(
            self._component(
                "public_contact",
                self.weights.public_contact,
                contact_qualified,
                (
                    "A public business email or contact page is identifiable."
                    if contact_qualified
                    else "No public business contact was observed."
                ),
                contact.field_name if contact else None,
                contact.source_url if contact else None,
            )
        )

        use_case = next(
            (
                item
                for item in record.opportunity_indicators
                if item.classification in {"verified_fact", "reasonable_observation"}
            ),
            None,
        )
        use_case_qualified = use_case is not None
        components.append(
            self._component(
                "analytics_use_case",
                self.weights.analytics_use_case,
                use_case_qualified,
                (
                    f"A potential analytics use case is supported by "
                    f"{use_case.indicator_type}."
                    if use_case
                    else "No evidence-supported analytics use case was observed."
                ),
                "opportunity_indicator",
                use_case.evidence_url if use_case else None,
            )
        )
        return components

    def _component(
        self,
        factor: str,
        max_points: int,
        qualified: bool,
        explanation: str,
        evidence_field: str | None,
        evidence_url: str | None,
    ) -> ComponentData:
        return ComponentData(
            factor=factor,
            points_awarded=max_points if qualified else 0,
            max_points=max_points,
            qualified=qualified,
            explanation=explanation,
            evidence_field=evidence_field,
            evidence_url=evidence_url,
        )
