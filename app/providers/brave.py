import httpx

from app.providers.search import SearchProviderError, SearchResult


class BraveSearchProvider:
    """Search discovery through the Brave Search API."""

    def __init__(self, api_key: str, base_url: str) -> None:
        self.api_key = api_key
        self.base_url = base_url

    def search(self, query: str, limit: int) -> list[SearchResult]:
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(
                    self.base_url,
                    params={"q": query, "count": limit},
                    headers={
                        "Accept": "application/json",
                        "X-Subscription-Token": self.api_key,
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SearchProviderError(str(exc)) from exc

        if not isinstance(payload, dict):
            raise SearchProviderError("Search provider returned invalid JSON")

        results: list[SearchResult] = []
        web = payload.get("web", {})
        for item in web.get("results", []):
            url = item.get("url")
            if not isinstance(url, str) or not url:
                continue
            results.append(
                SearchResult(
                    url=url,
                    title=str(item.get("title", "")),
                    description=str(item.get("description", "")),
                )
            )
        return results
