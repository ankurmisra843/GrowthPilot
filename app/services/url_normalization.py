from dataclasses import dataclass
from ipaddress import ip_address
from socket import gaierror, getaddrinfo
from urllib.parse import urlsplit


class InvalidStoreUrlError(ValueError):
    """Raised when a supplied store URL is invalid."""


class UnsafeUrlError(ValueError):
    """Raised when a URL resolves to a non-public network."""


@dataclass(frozen=True)
class NormalizedStoreUrl:
    url: str
    domain: str


def normalize_store_url(value: str) -> NormalizedStoreUrl:
    """Normalize a store URL to a public HTTP(S) origin and canonical domain."""

    raw = value.strip()
    if not raw:
        raise InvalidStoreUrlError("A store URL is required")

    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parsed = urlsplit(candidate)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise InvalidStoreUrlError("The store URL is malformed") from exc

    if parsed.scheme not in {"http", "https"} or not hostname:
        raise InvalidStoreUrlError("Use an http or https store URL")
    if parsed.username or parsed.password:
        raise InvalidStoreUrlError("Store URLs cannot contain credentials")
    if port not in {None, 80, 443}:
        raise InvalidStoreUrlError("Non-standard store URL ports are not supported")

    try:
        domain = hostname.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError as exc:
        raise InvalidStoreUrlError("The store domain is not valid") from exc

    if domain == "localhost" or domain.endswith((".localhost", ".local", ".internal")):
        raise InvalidStoreUrlError("Local or private domains are not supported")

    try:
        ip_address(domain)
    except ValueError:
        pass
    else:
        raise InvalidStoreUrlError("IP address store URLs are not supported")

    domain = domain.removeprefix("www.")
    return NormalizedStoreUrl(
        url=f"{parsed.scheme}://{domain}",
        domain=domain,
    )


def validate_public_url(value: str) -> None:
    """Verify that a URL hostname resolves only to public IP addresses."""

    parsed = urlsplit(value)
    hostname = parsed.hostname
    if not hostname:
        raise UnsafeUrlError("URL has no hostname")

    try:
        addresses = getaddrinfo(hostname, parsed.port or 443)
    except gaierror as exc:
        raise UnsafeUrlError("URL hostname could not be resolved") from exc

    for address in addresses:
        try:
            ip = ip_address(address[4][0])
        except ValueError as exc:
            raise UnsafeUrlError("URL resolved to an invalid address") from exc
        if not ip.is_global:
            raise UnsafeUrlError("URL resolves to a non-public network")
