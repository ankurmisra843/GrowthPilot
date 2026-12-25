from sqlalchemy.orm import sessionmaker

from app.database.models import ResearchRecord
from app.database.session import (
    create_database_engine,
    create_session_factory,
    init_database,
)
from app.services.fetcher import FetchResult, ResearchFetchError
from app.services.research import ResearchService


class FakeFetcher:
    def __init__(self, responses: list[FetchResult | Exception]) -> None:
        self.responses = responses

    def fetch(self, url: str) -> FetchResult:
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def create_service(
    responses: list[FetchResult | Exception],
) -> tuple[ResearchService, sessionmaker]:
    engine = create_database_engine("sqlite:///:memory:")
    init_database(engine)
    session_factory = create_session_factory(engine)
    return ResearchService(session_factory, FakeFetcher(responses)), session_factory


def test_duplicate_detection_and_persisted_research() -> None:
    service, session_factory = create_service(
        [
            FetchResult(
                url="https://example.com/",
                html="<html><head><title>Example</title></head>"
                '<script src="https://cdn.shopify.com/theme.js"></script></html>',
                status_code=200,
            )
        ]
    )

    record, duplicate = service.create("https://www.example.com/products")
    assert duplicate is False

    duplicate_record, duplicate = service.create("https://example.com")
    assert duplicate is True
    assert duplicate_record.id == record.id

    researched = service.research(record.id)
    assert researched.status == "complete"
    assert researched.profile is not None
    assert researched.profile.platform == "Shopify"
    assert researched.evidence

    with session_factory() as session:
        persisted = session.get(ResearchRecord, record.id)
        assert persisted is not None
        assert persisted.status == "complete"


def test_failed_research_can_be_retried() -> None:
    service, _ = create_service(
        [
            ResearchFetchError("temporary failure"),
            FetchResult(
                url="https://example.com/",
                html="<html><head><title>Example</title></head>"
                '<script src="https://cdn.shopify.com/theme.js"></script></html>',
                status_code=200,
            ),
        ]
    )
    record, _ = service.create("https://example.com")

    failed = service.research(record.id)
    assert failed.status == "failed"
    assert failed.profile is not None
    assert failed.profile.error_message == "temporary failure"

    retried = service.research(record.id)
    assert retried.status == "complete"
    assert retried.profile is not None
    assert retried.profile.research_status == "complete"
