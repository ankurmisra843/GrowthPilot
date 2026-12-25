from pydantic import ValidationError

from app.core.config import Settings


def test_settings_work_without_openrouter_key() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        openrouter_api_key=None,
    )

    assert settings.openrouter_enabled is False


def test_settings_reject_invalid_database_url() -> None:
    try:
        Settings(database_url="")
    except ValidationError:
        return

    raise AssertionError("An empty database URL should be rejected")
