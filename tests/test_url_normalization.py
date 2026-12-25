import pytest

from app.services.url_normalization import (
    InvalidStoreUrlError,
    normalize_store_url,
)


def test_normalizes_store_url_and_domain() -> None:
    result = normalize_store_url("https://www.Example.COM/products")

    assert result.url == "https://example.com"
    assert result.domain == "example.com"


def test_rejects_private_or_malformed_store_urls() -> None:
    with pytest.raises(InvalidStoreUrlError):
        normalize_store_url("http://127.0.0.1")

    with pytest.raises(InvalidStoreUrlError):
        normalize_store_url("ftp://example.com")
