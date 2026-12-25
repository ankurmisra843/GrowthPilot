from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings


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
