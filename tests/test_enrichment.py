from datetime import UTC, datetime

from app.database.models import EvidenceRecord, ResearchProfile
from app.services.enrichment import analyze_opportunities


def test_analyzes_verified_facts_and_reasonable_observations() -> None:
    profile = ResearchProfile(
        research_record_id=1,
        website_url="https://example.com/",
        canonical_domain="example.com",
        store_name="Example Store",
    )
    observed_at = datetime.now(UTC)
    evidence = [
        EvidenceRecord(
            research_record_id=1,
            field_name="approximate_catalogue_size",
            observed_value="250",
            source_url="https://example.com/",
            observed_at=observed_at,
            extraction_method="html",
            confidence=0.9,
        ),
        EvidenceRecord(
            research_record_id=1,
            field_name="product_categories",
            observed_value="Shoes, Bags, Accessories",
            source_url="https://example.com/",
            observed_at=observed_at,
            extraction_method="html",
            confidence=0.8,
        ),
        EvidenceRecord(
            research_record_id=1,
            field_name="market",
            observed_value="US, GB",
            source_url="https://example.com/",
            observed_at=observed_at,
            extraction_method="html",
            confidence=0.85,
        ),
        EvidenceRecord(
            research_record_id=1,
            field_name="advertising_activity",
            observed_value="gtag(",
            source_url="https://example.com/",
            observed_at=observed_at,
            extraction_method="html",
            confidence=0.65,
        ),
    ]

    indicators, report = analyze_opportunities(profile, evidence)

    assert {item.indicator_type for item in indicators} == {
        "large_catalogue",
        "multiple_categories",
        "multiple_markets",
        "visible_advertising",
    }
    assert {
        item.classification
        for item in indicators
        if item.indicator_type == "visible_advertising"
    } == {"reasonable_observation"}
    assert report.ai_hypotheses == []
    assert report.generated_by == "deterministic_rules"
    assert "No direct evidence" not in report.summary
    assert "not proof" in report.summary
    assert len(report.unknown_information) == 6


def test_report_keeps_missing_information_unknown() -> None:
    profile = ResearchProfile(
        research_record_id=1,
        website_url="https://example.com/",
        canonical_domain="example.com",
    )

    indicators, report = analyze_opportunities(profile, [])

    assert indicators == []
    assert len(report.unknown_information) == 10
    assert "no sufficiently reliable public indicators" in report.summary
