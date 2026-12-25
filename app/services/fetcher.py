from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.services.url_normalization import UnsafeUrlError, validate_public_url


class ResearchFetchError(RuntimeError):
    """Raised when a public store page cannot be fetched."""


@dataclass(frozen=True)
class FetchResult:
    url: str
    html: str
    status_code: int


class HttpxFetcher:
    """Fetch public pages with redirect and response-size safeguards."""

    def __init__(self, timeout: float = 10.0, max_bytes: int = 2_000_000) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes

    def fetch(self, url: str) -> FetchResult:
        current_url = url
        headers = {"User-Agent": "GrowthPilot/0.1 (+local research)"}

        try:
            with httpx.Client(timeout=self.timeout, headers=headers) as client:
                for _ in range(5):
                    validate_public_url(current_url)
                    response = client.get(current_url, follow_redirects=False)

                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise ResearchFetchError(
                                "Redirect response has no location"
                            )
                        current_url = urljoin(current_url, location)
                        continue

                    if response.status_code < 200 or response.status_code >= 300:
                        raise ResearchFetchError(
                            f"Store returned HTTP {response.status_code}"
                        )
                    if len(response.content) > self.max_bytes:
                        raise ResearchFetchError("Store response exceeds 2 MB")
                    return FetchResult(
                        url=str(response.url),
                        html=response.text,
                        status_code=response.status_code,
                    )
        except (httpx.HTTPError, UnsafeUrlError) as exc:
            raise ResearchFetchError(str(exc)) from exc

        raise ResearchFetchError("Store redirected too many times")
