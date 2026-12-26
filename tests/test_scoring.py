from datetime import UTC, datetime

from sqlalchemy.orm import sessionmaker

from app.database.models import (
    EvidenceRecord,
    LeadScore,
    OpportunityIndicator,
    ResearchProfile,
    ResearchRecord,
)
from app.database.session import (
    create_database_engine,
    create_session_factory,
    init_database,
)
from app.services.fetcher import FetchResult
from app.services.research import ResearchService
from app.services.scoring import LeadScoringService, ScoringWeights


class EmptyFetcher:
    def fetch(self, url: str) -> FetchResult:
        raise AssertionError("No fetch should occur in this test")


def create_scoring_context() -> tuple[
    LeadScoringService,
    ResearchService,
    sessionmaker,
]:
    engine = create_database_engine("sqlite:///:memory:")
    init_database(engine)
    session_factory = create_session_factory(engine)
    scoring = LeadScoringService(session_factory, ScoringWeights())
    research = ResearchService(session_factory, EmptyFetcher(), scoring)
    return scoring, research, session_factory


def test_full_evidence_scores_one_hundred_with_components() -> None:
    scoring, _, session_factory = create_scoring_context()
    observed_at = datetime.now(UTC)

    with session_factory() as session:
        record = ResearchRecord(
            canonical_domain="example.com",
            status="complete",
        )
        profile = ResearchProfile(
            research_record_id=1,
            website_url="https://example.com/",
            canonical_domain="example.com",
            store_name="Example Store",
            platform="Shopify",
            platform_confidence=0.95,
            product_categories=["Shoes", "Bags", "Accessories"],
            approximate_catalogue_size=250,
            public_email="hello@example.com",
            blog_presence=True,
        )
        record.profile = profile
        session.add(record)
        session.flush()
        profile.research_record_id = record.id
        evidence = [
            EvidenceRecord(
                research_record_id=record.id,
                field_name="platform",
                observed_value="Shopify",
                source_url="https://example.com/",
                observed_at=observed_at,
                extraction_method="html",
                confidence=0.95,
            ),
            EvidenceRecord(
                research_record_id=record.id,
                field_name="approximate_catalogue_size",
                observed_value="250",
                source_url="https://example.com/",
                observed_at=observed_at,
                extraction_method="html",
                confidence=0.9,
            ),
            EvidenceRecord(
                research_record_id=record.id,
                field_name="product_categories",
                observed_value="Shoes, Bags, Accessories",
                source_url="https://example.com/",
                observed_at=observed_at,
                extraction_method="html",
                confidence=0.8,
            ),
            EvidenceRecord(
                research_record_id=record.id,
                field_name="market",
                observed_value="US, GB",
                source_url="https://example.com/",
                observed_at=observed_at,
                extraction_method="html",
                confidence=0.85,
            ),
            EvidenceRecord(
                research_record_id=record.id,
                field_name="advertising_activity",
                observed_value="gtag(",
                source_url="https://example.com/",
                observed_at=observed_at,
                extraction_method="html",
                confidence=0.65,
            ),
            EvidenceRecord(
                research_record_id=record.id,
                field_name="growth_or_operational_challenge",
                observed_value="rapid business growth",
                source_url="https://example.com/",
                observed_at=observed_at,
                extraction_method="html",
                confidence=0.65,
            ),
            EvidenceRecord(
                research_record_id=record.id,
                field_name="public_email",
                observed_value="hello@example.com",
                source_url="https://example.com/",
                observed_at=observed_at,
                extraction_method="html",
                confidence=0.95,
            ),
        ]
        session.add_all(evidence)
        session.add(
            OpportunityIndicator(
                research_record_id=record.id,
                indicator_type="multiple_categories",
                observation="Multiple categories",
                evidence_url="https://example.com/",
                observed_at=observed_at,
                confidence=0.8,
                why_it_matters="Category reporting may help.",
                classification="verified_fact",
            )
        )
        session.commit()
        record_id = record.id

    score = scoring.score_record(record_id)

    assert score.status == "scored"
    assert score.base_score == 100
    assert score.final_score == 100
    assert len(score.components) == 8
    assert all(component.qualified for component in score.components)


def test_insufficient_and_genuinely_low_scores_are_separate() -> None:
    scoring, research, session_factory = create_scoring_context()

    with session_factory() as session:
        insufficient = ResearchRecord(
            canonical_domain="pending.example",
            status="pending",
        )
        low = ResearchRecord(
            canonical_domain="low.example",
            status="complete",
        )
        low.profile = ResearchProfile(
            research_record_id=1,
            website_url="https://low.example/",
            canonical_domain="low.example",
            platform="unknown",
        )
        session.add_all([insufficient, low])
        session.commit()
        insufficient_id = insufficient.id
        low_id = low.id

    insufficient_score = scoring.score_record(insufficient_id)
    low_score = scoring.score_record(low_id)

    assert insufficient_score.status == "insufficient_research"
    assert insufficient_score.final_score is None
    assert low_score.status == "scored"
    assert low_score.base_score == 0
    assert low_score.final_score == 0

    records = research.list_records(qualification_status="insufficient_research")
    assert [record.id for record in records] == [insufficient_id]

    records = research.list_records(qualification_status="scored")
    assert [record.id for record in records] == [low_id]


def test_manual_adjustment_is_explained_and_clamped() -> None:
    scoring, _, session_factory = create_scoring_context()

    with session_factory() as session:
        record = ResearchRecord(
            canonical_domain="example.com",
            status="complete",
        )
        record.profile = ResearchProfile(
            research_record_id=1,
            website_url="https://example.com/",
            canonical_domain="example.com",
            platform="unknown",
        )
        session.add(record)
        session.commit()
        record_id = record.id

    scoring.score_record(record_id)
    adjusted = scoring.adjust_score(
        record_id,
        25,
        "Public evidence indicates a strong enterprise account.",
    )

    assert adjusted.manual_adjustment == 25
    assert adjusted.final_score == 25
    assert adjusted.manual_adjustment_explanation
    assert "Public evidence" in adjusted.explanation

    clamped = scoring.adjust_score(
        record_id,
        100,
        "Maximum manual adjustment requested.",
    )
    assert clamped.final_score == 100

    with session_factory() as session:
        persisted = session.scalar(
            __import__("sqlalchemy")
            .select(LeadScore)
            .where(LeadScore.research_record_id == record_id)
        )
        assert persisted is not None
        assert persisted.manual_adjustment == 100
