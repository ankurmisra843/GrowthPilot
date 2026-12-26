from dataclasses import dataclass
from datetime import UTC, datetime

from app.database.models import EvidenceRecord, ResearchProfile

INDICATOR_TYPES = (
    "large_catalogue",
    "multiple_categories",
    "multiple_markets",
    "visible_promotions",
    "subscription_model",
    "multiple_sales_channels",
    "active_content_marketing",
    "visible_advertising",
    "complex_shipping",
    "growth_or_operational_challenges",
)


@dataclass(frozen=True)
class OpportunityIndicatorData:
    indicator_type: str
    observation: str
    evidence_url: str
    observed_at: datetime
    confidence: float
    why_it_matters: str
    classification: str


@dataclass(frozen=True)
class OpportunityReportData:
    summary: str
    verified_facts: list[dict[str, object]]
    reasonable_observations: list[dict[str, object]]
    ai_hypotheses: list[dict[str, object]]
    unknown_information: list[dict[str, object]]
    generated_by: str
    generated_at: datetime


def analyze_opportunities(
    profile: ResearchProfile,
    evidence: list[EvidenceRecord],
) -> tuple[list[OpportunityIndicatorData], OpportunityReportData]:
    """Create deterministic opportunity indicators and a transparent report."""

    evidence_by_field: dict[str, list[EvidenceRecord]] = {}
    for item in evidence:
        evidence_by_field.setdefault(item.field_name, []).append(item)

    indicators: list[OpportunityIndicatorData] = []

    size_items = evidence_by_field.get("approximate_catalogue_size", [])
    if size_items:
        try:
            size = int(size_items[0].observed_value)
        except ValueError:
            size = 0
        if size >= 100:
            indicators.append(
                _indicator(
                    "large_catalogue",
                    f"The public page reports approximately {size} products.",
                    size_items[0],
                    "A broad catalogue may make product performance and "
                    "inventory reporting useful.",
                    "verified_fact",
                )
            )

    category_items = evidence_by_field.get("product_categories", [])
    if category_items:
        categories = _split_values(category_items[0].observed_value)
        if len(categories) >= 3:
            indicators.append(
                _indicator(
                    "multiple_categories",
                    "Multiple product categories are visible: " + ", ".join(categories),
                    category_items[0],
                    "Category-level reporting can help compare product "
                    "performance and customer demand.",
                    "verified_fact",
                )
            )

    market_items = evidence_by_field.get("market", [])
    if market_items:
        markets = _split_values(market_items[0].observed_value)
        if len(markets) >= 2:
            indicators.append(
                _indicator(
                    "multiple_markets",
                    "Multiple geographical markets are publicly indicated: "
                    + ", ".join(markets),
                    market_items[0],
                    "Geographical reporting may help compare market "
                    "performance and regional behaviour.",
                    "verified_fact",
                )
            )

    _add_direct_indicator(
        indicators,
        evidence_by_field,
        field_name="promotions_visible",
        indicator_type="visible_promotions",
        observation_prefix="Visible promotions or discounts are present:",
        why_it_matters="Promotion and discount reporting can help assess "
        "offer effectiveness and margin impact.",
    )
    _add_direct_indicator(
        indicators,
        evidence_by_field,
        field_name="subscription_model_visible",
        indicator_type="subscription_model",
        observation_prefix="A subscription or recurring-purchase model is visible:",
        why_it_matters="Recurring purchase behaviour may require cohort, "
        "retention, and subscription reporting.",
    )

    social_items = evidence_by_field.get("social_links", [])
    if social_items:
        channels = _split_values(social_items[0].observed_value)
        if len(channels) >= 2:
            indicators.append(
                _indicator(
                    "multiple_sales_channels",
                    "Multiple public business channels are visible: "
                    + ", ".join(channels),
                    social_items[0],
                    "Cross-channel reporting may help compare acquisition "
                    "and sales performance.",
                    "verified_fact",
                )
            )

    blog_items = evidence_by_field.get("blog_presence", [])
    if blog_items:
        indicators.append(
            _indicator(
                "active_content_marketing",
                "A public blog or content section is visible.",
                blog_items[0],
                "Content attribution and campaign reporting may help "
                "measure the commercial impact of content.",
                "verified_fact",
            )
        )

    _add_reasonable_indicator(
        indicators,
        evidence_by_field,
        field_name="advertising_activity",
        indicator_type="visible_advertising",
        observation_prefix="Public marketing-tool signatures are visible:",
        why_it_matters="Advertising attribution and campaign reporting may "
        "be useful, but the signature alone does not prove an active campaign.",
    )
    _add_reasonable_indicator(
        indicators,
        evidence_by_field,
        field_name="complex_shipping",
        indicator_type="complex_shipping",
        observation_prefix="Potentially complex shipping arrangements are visible:",
        why_it_matters="Fulfilment and shipping reporting may help compare "
        "delivery costs, regions, and operational complexity.",
    )
    _add_reasonable_indicator(
        indicators,
        evidence_by_field,
        field_name="growth_or_operational_challenge",
        indicator_type="growth_or_operational_challenges",
        observation_prefix="A publicly stated growth or operational challenge is visible:",
        why_it_matters="Operational reporting may help monitor the stated "
        "challenge, but this does not confirm an analytics problem.",
    )

    observed_types = {item.indicator_type for item in indicators}
    unknown_information = [
        {
            "indicator": indicator_type,
            "status": "unknown",
            "reason": "No sufficiently reliable public evidence was observed.",
        }
        for indicator_type in INDICATOR_TYPES
        if indicator_type not in observed_types
    ]

    verified_facts = [
        _indicator_dict(item)
        for item in indicators
        if item.classification == "verified_fact"
    ]
    reasonable_observations = [
        _indicator_dict(item)
        for item in indicators
        if item.classification == "reasonable_observation"
    ]
    ai_hypotheses: list[dict[str, object]] = []

    summary = _build_summary(profile, indicators)
    report = OpportunityReportData(
        summary=summary,
        verified_facts=verified_facts,
        reasonable_observations=reasonable_observations,
        ai_hypotheses=ai_hypotheses,
        unknown_information=unknown_information,
        generated_by="deterministic_rules",
        generated_at=datetime.now(UTC),
    )
    return indicators, report


def _indicator(
    indicator_type: str,
    observation: str,
    evidence: EvidenceRecord,
    why_it_matters: str,
    classification: str,
) -> OpportunityIndicatorData:
    return OpportunityIndicatorData(
        indicator_type=indicator_type,
        observation=observation,
        evidence_url=evidence.source_url,
        observed_at=evidence.observed_at,
        confidence=evidence.confidence,
        why_it_matters=why_it_matters,
        classification=classification,
    )


def _add_direct_indicator(
    indicators: list[OpportunityIndicatorData],
    evidence_by_field: dict[str, list[EvidenceRecord]],
    *,
    field_name: str,
    indicator_type: str,
    observation_prefix: str,
    why_it_matters: str,
) -> None:
    items = evidence_by_field.get(field_name, [])
    if items:
        indicators.append(
            _indicator(
                indicator_type,
                f"{observation_prefix} {items[0].observed_value}",
                items[0],
                why_it_matters,
                "verified_fact",
            )
        )


def _add_reasonable_indicator(
    indicators: list[OpportunityIndicatorData],
    evidence_by_field: dict[str, list[EvidenceRecord]],
    *,
    field_name: str,
    indicator_type: str,
    observation_prefix: str,
    why_it_matters: str,
) -> None:
    items = evidence_by_field.get(field_name, [])
    if items:
        indicators.append(
            _indicator(
                indicator_type,
                f"{observation_prefix} {items[0].observed_value}",
                items[0],
                why_it_matters,
                "reasonable_observation",
            )
        )


def _split_values(value: str) -> list[str]:
    values = [item.strip() for item in value.split(",") if item.strip()]
    return list(dict.fromkeys(values))


def _indicator_dict(item: OpportunityIndicatorData) -> dict[str, object]:
    return {
        "indicator_type": item.indicator_type,
        "observation": item.observation,
        "evidence_url": item.evidence_url,
        "observed_at": item.observed_at.isoformat(),
        "confidence": item.confidence,
        "why_it_matters": item.why_it_matters,
        "classification": item.classification,
    }


def _build_summary(
    profile: ResearchProfile,
    indicators: list[OpportunityIndicatorData],
) -> str:
    store_name = profile.store_name or profile.canonical_domain
    if not indicators:
        return (
            f"{store_name} has no sufficiently reliable public indicators "
            "of an ecommerce analytics opportunity. Missing information "
            "is unknown. No direct evidence indicates dissatisfaction with "
            "a current analytics solution."
        )

    phrases = [
        item.observation.rstrip(".")
        for item in indicators
        if item.classification in {"verified_fact", "reasonable_observation"}
    ]
    return (
        f"{store_name} has publicly observable characteristics that may "
        f"make ecommerce analytics useful: {'; '.join(phrases)}. "
        "These are potential indicators, not proof of an analytics problem "
        "or dissatisfaction with a current solution."
    )
