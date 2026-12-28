from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings
from app.services.fetcher import FetchResult


class FakeFetcher:
    def fetch(self, url: str) -> FetchResult:
        return FetchResult(
            url="https://example.com/",
            html="<html><head><title>Example Store</title></head>"
            '<script src="https://cdn.shopify.com/theme.js"></script></html>',
            status_code=200,
        )


class FakeAIProvider:
    def __init__(self) -> None:
        self.call_count = 0

    def analyze(self, prompt: str) -> dict[str, object]:
        self.call_count += 1
        return {
            "research_summary": "A Shopify store.",
            "analytics_opportunity_analysis": "Category reporting may help.",
            "research_report": (
                "Potential indicators are not proof of an analytics problem."
            ),
            "hypotheses": [],
            "unknown_information": ["Catalogue size"],
        }


def test_health_endpoint_works_without_ai_key() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "connected",
        "ai_enabled": False,
    }


def test_create_and_research_endpoint_persists_profile() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings, fetcher=FakeFetcher())

    with TestClient(app) as client:
        response = client.post(
            "/research",
            json={"url": "https://www.example.com/products"},
        )
        duplicate = client.post(
            "/research",
            json={"url": "https://example.com"},
        )
        records = client.get("/research")

    assert response.status_code == 200
    record = response.json()["record"]
    assert record["status"] == "complete"
    assert record["profile"]["platform"] == "Shopify"
    assert record["evidence"]
    assert record["lead_score"]["status"] == "scored"
    assert record["lead_score"]["base_score"] == 15
    assert record["opportunity_report"]["generated_by"] == "deterministic_rules"
    assert record["opportunity_report"]["ai_hypotheses"] == []
    assert record["opportunity_indicators"] == []
    assert duplicate.json()["duplicate"] is True
    assert len(records.json()) == 1


def test_search_discovery_is_disabled_without_configuration() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.post(
            "/research/discover",
            json={"query": "example ecommerce", "limit": 5},
        )

    assert response.status_code == 503


def test_csv_style_import_creates_multiple_records() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings, fetcher=FakeFetcher())

    with TestClient(app) as client:
        response = client.post(
            "/research/import",
            json={
                "prospects": [
                    {
                        "url": "https://example.com",
                        "name": "First",
                        "research_now": True,
                    },
                    {
                        "url": "https://example.org",
                        "name": "Second",
                        "research_now": True,
                    },
                ]
            },
        )

    assert response.status_code == 200
    assert response.json()["created"] == 2
    assert response.json()["failed"] == 0


def test_manual_score_adjustment_requires_explanation() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings, fetcher=FakeFetcher())

    with TestClient(app) as client:
        created = client.post(
            "/research",
            json={"url": "https://example.com"},
        )
        record_id = created.json()["record"]["id"]
        adjusted = client.post(
            f"/research/{record_id}/adjust-score",
            json={
                "adjustment": 10,
                "explanation": "Verified enterprise account evidence.",
            },
        )
        invalid = client.post(
            f"/research/{record_id}/adjust-score",
            json={"adjustment": 10, "explanation": "bad"},
        )

    assert adjusted.status_code == 200
    assert adjusted.json()["manual_adjustment"] == 10
    assert adjusted.json()["manual_adjustment_explanation"]
    assert invalid.status_code == 422


def test_score_filter_and_sort_separate_insufficient_records() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings, fetcher=FakeFetcher())

    with TestClient(app) as client:
        client.post(
            "/research",
            json={"url": "https://example.com"},
        )
        client.post(
            "/research",
            json={
                "url": "https://example.org",
                "research_now": False,
            },
        )
        scored = client.get(
            "/research",
            params={
                "qualification_status": "scored",
                "sort_score": "desc",
                "min_score": 10,
            },
        )
        insufficient = client.get(
            "/research",
            params={"qualification_status": "insufficient_research"},
        )

    assert scored.status_code == 200
    assert len(scored.json()) == 1
    assert scored.json()[0]["lead_score"]["final_score"] == 15
    assert insufficient.status_code == 200
    assert len(insufficient.json()) == 1
    assert insufficient.json()[0]["lead_score"]["status"] == ("insufficient_research")


def test_optional_ai_analysis_is_disabled_without_key() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings, fetcher=FakeFetcher())

    with TestClient(app) as client:
        created = client.post(
            "/research",
            json={"url": "https://example.com"},
        )
        response = client.post(
            f"/research/{created.json()['record']['id']}/ai-analysis"
        )

    assert response.status_code == 503


def test_ai_analysis_endpoint_caches_completed_output() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    provider = FakeAIProvider()
    app = create_app(
        settings,
        fetcher=FakeFetcher(),
        ai_provider=provider,
    )

    with TestClient(app) as client:
        created = client.post(
            "/research",
            json={"url": "https://example.com"},
        )
        record_id = created.json()["record"]["id"]
        first = client.post(f"/research/{record_id}/ai-analysis")
        second = client.post(f"/research/{record_id}/ai-analysis")

    assert first.status_code == 200
    assert first.json()["cached"] is False
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert provider.call_count == 1
