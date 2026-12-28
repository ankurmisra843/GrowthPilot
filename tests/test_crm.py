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


def create_client() -> TestClient:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )
    app = create_app(settings, fetcher=FakeFetcher())
    return TestClient(app)


def test_crm_summary_filters_edit_notes_history_and_export() -> None:
    with create_client() as client:
        complete = client.post(
            "/research",
            json={"url": "https://example.com"},
        )
        pending = client.post(
            "/research",
            json={
                "url": "https://example.org",
                "research_now": False,
            },
        )
        record_id = complete.json()["record"]["id"]

        summary = client.get("/crm/summary")
        edited = client.patch(
            f"/research/{record_id}",
            json={
                "store_name": "Edited Store",
                "market": "US",
                "product_categories": ["Shoes", "Accessories"],
                "public_email": "hello@example.com",
            },
        )
        filtered = client.get(
            "/research",
            params={
                "search": "Edited",
                "country": "US",
                "category": "Shoes",
                "research_status": "complete",
                "sort_date": "research_desc",
            },
        )
        note = client.post(
            f"/research/{record_id}/notes",
            json={"note": "Follow up after the next review."},
        )
        notes = client.get(f"/research/{record_id}/notes")
        history = client.get(f"/research/{record_id}/history")
        export = client.get("/research/export")

        assert summary.status_code == 200
        assert summary.json() == {
            "total_stores": 2,
            "stores_researched": 1,
            "shopify_stores": 1,
            "woocommerce_stores": 0,
            "other_platforms": 0,
            "high_potential_prospects": 0,
            "research_failures": 0,
            "pending_research": 1,
            "average_qualification_score": 15.0,
        }
        assert edited.status_code == 200
        assert edited.json()["name"] == "Edited Store"
        assert edited.json()["profile"]["market"] == "US"
        assert filtered.status_code == 200
        assert [item["id"] for item in filtered.json()] == [record_id]
        assert note.status_code == 200
        assert notes.status_code == 200
        assert notes.json()[0]["note"] == "Follow up after the next review."
        assert history.status_code == 200
        assert {item["action"] for item in history.json()} >= {
            "research_started",
            "research_completed",
            "profile_updated",
            "note_added",
        }
        assert export.status_code == 200
        assert "text/csv" in export.headers["content-type"]
        assert "Edited Store" in export.text

        deleted = client.delete(f"/research/{pending.json()['record']['id']}")
        assert deleted.status_code == 204
        assert client.get("/crm/summary").json()["total_stores"] == 1
