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
