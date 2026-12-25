from dataclasses import dataclass
from typing import Protocol

from app.core.config import Settings


class SearchProviderError(RuntimeError):
    """Raised when configured search discovery fails."""


class SearchProviderDisabledError(RuntimeError):
    """Raised when search discovery is not configured."""


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    description: str


class SearchProvider(Protocol):
    def search(self, query: str, limit: int) -> list[SearchResult]: ...


class DisabledSearchProvider:
    def search(self, query: str, limit: int) -> list[SearchResult]:
        raise SearchProviderDisabledError(
            "Search discovery is disabled; configure SEARCH_PROVIDER and SEARCH_API_KEY"
        )


def create_search_provider(settings: Settings) -> SearchProvider:
    if not settings.search_enabled:
        return DisabledSearchProvider()

    from app.providers.brave import BraveSearchProvider

    api_key = settings.search_api_key.get_secret_value()
    return BraveSearchProvider(api_key, settings.search_base_url)
