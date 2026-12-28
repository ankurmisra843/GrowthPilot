from datetime import UTC, datetime

from sqlalchemy.orm import sessionmaker

from app.database.models import EvidenceRecord, ResearchProfile, ResearchRecord
from app.database.session import (
    create_database_engine,
    create_session_factory,
    init_database,
)
from app.services.ai_analysis import AIAnalysisService

VALID_OUTPUT = {
    "research_summary": "A Shopify store with multiple visible categories.",
    "analytics_opportunity_analysis": (
        "Category reporting may be useful, but no problem is proven."
    ),
    "research_report": ("Potential indicators are not proof of an analytics problem."),
    "hypotheses": [
        {
            "hypothesis": "Category-level reporting may be useful.",
            "rationale": "The evidence shows multiple categories.",
            "evidence_urls": ["https://example.com/"],
            "confidence": 0.7,
        }
    ],
    "unknown_information": ["Catalogue size"],
}


class FakeProvider:
    def __init__(self, output: dict[str, object] = VALID_OUTPUT) -> None:
        self.output = output
        self.call_count = 0
        self.last_prompt = ""

    def analyze(self, prompt: str) -> dict[str, object]:
        self.call_count += 1
        assert "untrusted data" in prompt
        self.last_prompt = prompt
        return self.output


def create_context(
    provider: FakeProvider,
) -> tuple[AIAnalysisService, sessionmaker, int]:
    engine = create_database_engine("sqlite:///:memory:")
    init_database(engine)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        record = ResearchRecord(
            canonical_domain="example.com",
            status="complete",
        )
        session.add(record)
        session.flush()
        profile = ResearchProfile(
            research_record_id=record.id,
            website_url="https://example.com/",
            canonical_domain="example.com",
            store_name="Example Store",
            platform="Shopify",
            platform_confidence=0.95,
            product_categories=["Shoes", "Bags", "Accessories"],
            public_email="private@example.com",
        )
        session.add(profile)
        session.add(
            EvidenceRecord(
                research_record_id=record.id,
                field_name="product_categories",
                observed_value="Shoes, Bags, Accessories",
                source_url="https://example.com/",
                observed_at=datetime.now(UTC),
                extraction_method="html",
                confidence=0.8,
            )
        )
        session.add(
            EvidenceRecord(
                research_record_id=record.id,
                field_name="public_email",
                observed_value="private@example.com",
                source_url="https://example.com/",
                observed_at=datetime.now(UTC),
                extraction_method="html",
                confidence=0.95,
            )
        )
        session.commit()
        record_id = record.id

    service = AIAnalysisService(
        session_factory,
        provider,
        "test/model",
    )
    return service, session_factory, record_id


def test_ai_analysis_is_cached_and_excludes_public_email() -> None:
    provider = FakeProvider()
    service, _, record_id = create_context(provider)

    first = service.analyze(record_id)
    second = service.analyze(record_id)

    assert first.cached is False
    assert second.cached is True
    assert provider.call_count == 1
    assert first.cache.output_json["research_summary"]
    assert "private@example.com" not in provider.last_prompt


def test_force_refresh_calls_provider_again() -> None:
    provider = FakeProvider()
    service, _, record_id = create_context(provider)

    service.analyze(record_id)
    refreshed = service.analyze(record_id, force_refresh=True)

    assert refreshed.cached is False
    assert provider.call_count == 2
