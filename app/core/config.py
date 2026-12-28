from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    """Validated application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "GrowthPilot"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    database_url: str = "sqlite:///./data/growthpilot.db"

    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_base_url: str = "http://127.0.0.1:8000"

    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    openrouter_max_tokens: int = Field(default=1200, ge=128, le=4096)

    search_provider: Literal["disabled", "brave"] = "disabled"
    search_api_key: SecretStr | None = None
    search_base_url: str = "https://api.search.brave.com/res/v1/web/search"

    score_confirmed_platform_points: int = Field(default=15, ge=0, le=100)
    score_substantial_catalogue_points: int = Field(default=15, ge=0, le=100)
    score_multiple_categories_points: int = Field(default=10, ge=0, le=100)
    score_multiple_markets_points: int = Field(default=10, ge=0, le=100)
    score_visible_marketing_points: int = Field(default=10, ge=0, le=100)
    score_business_growth_points: int = Field(default=15, ge=0, le=100)
    score_public_contact_points: int = Field(default=10, ge=0, le=100)
    score_analytics_use_case_points: int = Field(default=15, ge=0, le=100)
    score_substantial_catalogue_size: int = Field(default=100, ge=1)
    score_multiple_category_count: int = Field(default=3, ge=1)
    score_multiple_market_count: int = Field(default=2, ge=1)
    high_potential_threshold: int = Field(default=70, ge=0, le=100)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        try:
            make_url(value)
        except ArgumentError as exc:
            raise ValueError("DATABASE_URL is not a valid SQLAlchemy URL") from exc
        return value

    @field_validator("openrouter_api_key", mode="before")
    @classmethod
    def normalize_api_key(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("openrouter_base_url", "api_base_url", "search_base_url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("URL must use http or https and include a host")
        return value.rstrip("/")

    @property
    def openrouter_enabled(self) -> bool:
        return bool(
            self.openrouter_api_key
            and self.openrouter_api_key.get_secret_value().strip()
        )

    @property
    def search_enabled(self) -> bool:
        return bool(
            self.search_provider == "brave"
            and self.search_api_key
            and self.search_api_key.get_secret_value().strip()
        )

    @model_validator(mode="after")
    def validate_score_weights(self) -> "Settings":
        total = (
            self.score_confirmed_platform_points
            + self.score_substantial_catalogue_points
            + self.score_multiple_categories_points
            + self.score_multiple_markets_points
            + self.score_visible_marketing_points
            + self.score_business_growth_points
            + self.score_public_contact_points
            + self.score_analytics_use_case_points
        )
        if total != 100:
            raise ValueError("Configured lead score weights must add up to 100")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings loaded from the process environment."""

    return Settings()
