from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


class ResearchExtractionError(RuntimeError):
    """Raised when a page cannot be parsed into a research profile."""


@dataclass(frozen=True)
class EvidenceData:
    field_name: str
    observed_value: str
    source_url: str
    extraction_method: str
    confidence: float


@dataclass(frozen=True)
class ResearchProfileData:
    store_name: str | None
    website_url: str
    canonical_domain: str
    market: str | None
    platform: str
    platform_confidence: float
    product_categories: list[str]
    approximate_catalogue_size: int | None
    currency: str | None
    visible_pricing: list[dict[str, object]]
    shipping_information: str | None
    returns_information: str | None
    contact_page_url: str | None
    about_page_url: str | None
    public_email: str | None
    social_links: list[str]
    blog_presence: bool
    research_status: str
    error_message: str | None
    last_researched_at: datetime
    evidence: list[EvidenceData] = field(default_factory=list)


def extract_research_profile(
    html: str,
    source_url: str,
    canonical_domain: str,
) -> ResearchProfileData:
    """Extract evidence-backed facts from public store HTML."""

    if not html.strip():
        raise ResearchExtractionError("Store page contained no HTML")

    soup = BeautifulSoup(html, "lxml")
    evidence: list[EvidenceData] = []

    def add_evidence(
        field_name: str,
        observed_value: str,
        extraction_method: str,
        confidence: float,
    ) -> None:
        evidence.append(
            EvidenceData(
                field_name=field_name,
                observed_value=observed_value,
                source_url=source_url,
                extraction_method=extraction_method,
                confidence=confidence,
            )
        )

    store_name = _extract_store_name(soup)
    if store_name:
        add_evidence(
            "store_name",
            store_name,
            "html_metadata",
            0.9,
        )

    markets = _extract_markets(soup)
    market = markets[0] if markets else None
    if market:
        add_evidence("market", ", ".join(markets), "html_metadata", 0.85)

    platform, platform_confidence, platform_evidence = _extract_platform(
        html,
        soup,
    )
    add_evidence(
        "platform",
        platform_evidence,
        "html_signature_scan",
        platform_confidence,
    )

    categories = _extract_categories(soup)
    if categories:
        add_evidence(
            "product_categories",
            ", ".join(categories),
            "navigation_links",
            0.75,
        )

    catalogue_size = _extract_catalogue_size(soup)
    if catalogue_size is not None:
        add_evidence(
            "approximate_catalogue_size",
            str(catalogue_size),
            "html_catalogue_metadata",
            0.8,
        )

    currency, visible_pricing = _extract_pricing(soup)
    if currency:
        add_evidence("currency", currency, "json_ld", 0.95)
    if visible_pricing:
        add_evidence(
            "visible_pricing",
            json.dumps(visible_pricing, ensure_ascii=True),
            "json_ld",
            0.95,
        )

    shipping = _extract_policy(soup, {"shipping", "delivery"})
    if shipping:
        add_evidence("shipping_information", shipping, "policy_link", 0.8)

    returns = _extract_policy(soup, {"return", "refund", "exchange"})
    if returns:
        add_evidence("returns_information", returns, "policy_link", 0.8)

    contact_url = _extract_page_url(soup, source_url, {"contact"})
    if contact_url:
        add_evidence("contact_page_url", contact_url, "navigation_link", 0.9)

    about_url = _extract_page_url(soup, source_url, {"about"})
    if about_url:
        add_evidence("about_page_url", about_url, "navigation_link", 0.9)

    public_email = _extract_email(soup)
    if public_email:
        add_evidence("public_email", public_email, "visible_email", 0.95)

    social_links = _extract_social_links(soup, source_url)
    if social_links:
        add_evidence(
            "social_links",
            ", ".join(social_links),
            "navigation_link",
            0.95,
        )

    blog_presence = _has_blog(soup)
    if blog_presence:
        add_evidence("blog_presence", "true", "navigation_link", 0.85)

    promotions = _extract_visible_promotions(soup)
    if promotions:
        add_evidence(
            "promotions_visible",
            ", ".join(promotions),
            "visible_page_text",
            0.75,
        )

    subscription = _extract_subscription_model(soup)
    if subscription:
        add_evidence(
            "subscription_model_visible",
            subscription,
            "visible_page_text",
            0.75,
        )

    advertising = _extract_advertising_signatures(html)
    if advertising:
        add_evidence(
            "advertising_activity",
            ", ".join(advertising),
            "public_script_signature",
            0.65,
        )

    complex_shipping = _extract_complex_shipping(soup)
    if complex_shipping:
        add_evidence(
            "complex_shipping",
            complex_shipping,
            "visible_page_text",
            0.65,
        )

    growth_challenge = _extract_growth_challenge(soup)
    if growth_challenge:
        add_evidence(
            "growth_or_operational_challenge",
            growth_challenge,
            "visible_page_text",
            0.65,
        )

    return ResearchProfileData(
        store_name=store_name,
        website_url=source_url,
        canonical_domain=canonical_domain,
        market=market,
        platform=platform,
        platform_confidence=platform_confidence,
        product_categories=categories,
        approximate_catalogue_size=catalogue_size,
        currency=currency,
        visible_pricing=visible_pricing,
        shipping_information=shipping,
        returns_information=returns,
        contact_page_url=contact_url,
        about_page_url=about_url,
        public_email=public_email,
        social_links=social_links,
        blog_presence=blog_presence,
        research_status="complete",
        error_message=None,
        last_researched_at=datetime.now(UTC),
        evidence=evidence,
    )


def _json_ld_nodes(soup: BeautifulSoup) -> list[dict[str, object]]:
    nodes: list[dict[str, object]] = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            payload = json.loads(script.get_text())
        except json.JSONDecodeError:
            continue
        stack = [payload]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                nodes.append(item)
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
    return nodes


def _extract_store_name(soup: BeautifulSoup) -> str | None:
    for node in _json_ld_nodes(soup):
        value = node.get("name")
        if isinstance(value, str) and value.strip():
            return value.strip()

    meta = soup.select_one('meta[property="og:site_name"]')
    if meta and meta.get("content"):
        return str(meta["content"]).strip()

    title = soup.title
    if title and title.get_text(strip=True):
        return title.get_text(strip=True)
    return None


def _extract_markets(soup: BeautifulSoup) -> list[str]:
    markets: list[str] = []
    for node in _json_ld_nodes(soup):
        address = node.get("address")
        if isinstance(address, dict):
            country = address.get("addressCountry")
            if isinstance(country, str) and country.strip():
                markets.append(country.strip())

    for link in soup.select("link[hreflang]"):
        value = str(link.get("hreflang", "")).strip()
        if "-" in value:
            markets.append(value.split("-", 1)[1].upper())

    locale = soup.select_one('meta[property="og:locale"]')
    if locale and locale.get("content"):
        value = str(locale["content"])
        if "_" in value:
            markets.append(value.split("_", 1)[1].upper())

    language = soup.html.get("lang") if soup.html else None
    if isinstance(language, str) and "-" in language:
        markets.append(language.split("-", 1)[1].upper())
    return _deduplicate(markets)


def _extract_platform(
    html: str,
    soup: BeautifulSoup,
) -> tuple[str, float, str]:
    text = html.lower()
    signatures = {
        "Shopify": (
            "cdn.shopify.com",
            "shopify.theme",
            "shopify-section",
            "shopify.shop",
            "myshopify.com",
            "shopify_pay",
            "/cdn/shop/",
        ),
        "WooCommerce": (
            "woocommerce",
            "wc-block",
            "wp-json/wc",
            "woocommerce_params",
            "wp-content/plugins/woocommerce",
        ),
        "Magento": ("mage/cookies", "mage.cookies", "static/version"),
        "BigCommerce": ("bigcommerce", "stencil-utils", "cdn11.bigcommerce.com"),
        "Wix": ("static.wixstatic.com", "x-wix-", "wix.com"),
        "Squarespace": ("squarespace-cdn", "static.squarespace"),
        "PrestaShop": ("prestashop", "blockcart"),
    }
    matches: list[str] = []
    matched_signatures: list[str] = []
    for platform, platform_signatures in signatures.items():
        matched = [item for item in platform_signatures if item in text]
        if matched:
            matches.append(platform)
            matched_signatures.extend(matched)

    script_sources = " ".join(
        str(script.get("src", "")) for script in soup.select("script[src]")
    )
    if "shopify" in script_sources.lower() and "Shopify" not in matches:
        matches.append("Shopify")
        matched_signatures.append("script src")

    if len(matches) == 1:
        platform = matches[0]
        confidence = 0.95 if platform in {"Shopify", "WooCommerce"} else 0.9
        return platform, confidence, f"{platform}: {', '.join(matched_signatures)}"
    if len(matches) > 1:
        return "unknown", 0.0, "Conflicting platform signatures"
    return "unknown", 0.0, "No recognized ecommerce platform signatures"


def _extract_categories(soup: BeautifulSoup) -> list[str]:
    categories: list[str] = []
    for node in _json_ld_nodes(soup):
        for key in ("category", "productCategory"):
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                categories.append(value.strip())

    for link in soup.select("a[href]"):
        href = str(link.get("href", "")).lower()
        if any(
            marker in href
            for marker in (
                "/collections/",
                "/category/",
                "/product-category/",
            )
        ):
            label = link.get_text(" ", strip=True)
            if label and "/collections/all" not in href:
                categories.append(label)

    return _deduplicate(categories)


def _extract_catalogue_size(soup: BeautifulSoup) -> int | None:
    for node in _json_ld_nodes(soup):
        for key in ("numberOfItems", "itemCount"):
            value = node.get(key)
            if isinstance(value, (int, float)) and value >= 0:
                return int(value)

    for element in soup.select("[data-product-count], [data-item-count]"):
        value = element.get("data-product-count") or element.get("data-item-count")
        if value and str(value).isdigit():
            return int(value)
    return None


def _extract_pricing(
    soup: BeautifulSoup,
) -> tuple[str | None, list[dict[str, object]]]:
    currency: str | None = None
    pricing: list[dict[str, object]] = []
    for node in _json_ld_nodes(soup):
        offers = node.get("offers")
        offer_nodes = offers if isinstance(offers, list) else [offers]
        for offer in offer_nodes:
            if not isinstance(offer, dict):
                continue
            price = offer.get("price")
            price_currency = offer.get("priceCurrency")
            if isinstance(price_currency, str) and price_currency.strip():
                currency = price_currency.strip().upper()
            if price is not None:
                item: dict[str, object] = {"price": str(price)}
                if currency:
                    item["currency"] = currency
                pricing.append(item)
    return currency, pricing


def _extract_policy(soup: BeautifulSoup, terms: set[str]) -> str | None:
    for link in soup.select("a[href]"):
        text = link.get_text(" ", strip=True).lower()
        href = str(link.get("href", "")).lower()
        if any(term in text or term in href for term in terms):
            label = link.get_text(" ", strip=True)
            if label:
                return label
    return None


def _extract_page_url(
    soup: BeautifulSoup,
    source_url: str,
    terms: set[str],
) -> str | None:
    for link in soup.select("a[href]"):
        href = str(link.get("href", ""))
        label = link.get_text(" ", strip=True).lower()
        path = urlsplit(href).path.lower()
        if any(term in label or term in path for term in terms):
            return urljoin(source_url, href)
    return None


def _extract_email(soup: BeautifulSoup) -> str | None:
    email_pattern = re.compile(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        re.IGNORECASE,
    )
    for link in soup.select('a[href^="mailto:"]'):
        value = str(link.get("href", ""))[7:].split("?", 1)[0]
        if email_pattern.fullmatch(value):
            return value

    match = email_pattern.search(soup.get_text(" ", strip=True))
    return match.group(0) if match else None


def _extract_social_links(soup: BeautifulSoup, source_url: str) -> list[str]:
    hosts = (
        "facebook.com",
        "instagram.com",
        "linkedin.com",
        "youtube.com",
        "tiktok.com",
        "pinterest.com",
        "x.com",
        "twitter.com",
    )
    links: list[str] = []
    for link in soup.select("a[href]"):
        href = str(link.get("href", ""))
        if any(host in href.lower() for host in hosts):
            links.append(urljoin(source_url, href))
    return _deduplicate(links)


def _has_blog(soup: BeautifulSoup) -> bool:
    for link in soup.select("a[href]"):
        href = str(link.get("href", "")).lower()
        if any(
            marker in href for marker in ("/blog", "/journal", "/news", "/articles")
        ):
            return True
    return False


def _extract_visible_promotions(soup: BeautifulSoup) -> list[str]:
    text = soup.get_text(" ", strip=True)
    patterns = (
        r"\b(?:sale|discount|coupon|promo(?:tion)?|special offer)\b",
        r"\b\d+\s*%\s*(?:off|discount)\b",
    )
    matches = []
    for pattern in patterns:
        matches.extend(
            match.group(0) for match in re.finditer(pattern, text, re.IGNORECASE)
        )
    return _deduplicate(matches)


def _extract_subscription_model(soup: BeautifulSoup) -> str | None:
    text = soup.get_text(" ", strip=True)
    patterns = (
        r"\bsubscribe\s*(?:&|and)?\s*save\b",
        r"\bsubscription\b",
        r"\brecurring purchase\b",
        r"\bmonthly membership\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(0)
    return None


def _extract_advertising_signatures(html: str) -> list[str]:
    signatures = (
        "googleads",
        "googletagmanager",
        "google-analytics",
        "gtag(",
        "fbq(",
        "facebook pixel",
        "adsbygoogle",
        "doubleclick",
        "pinterest tag",
        "tiktok pixel",
    )
    text = html.lower()
    return [signature for signature in signatures if signature in text]


def _extract_complex_shipping(soup: BeautifulSoup) -> str | None:
    text = soup.get_text(" ", strip=True)
    patterns = (
        r"\binternational shipping\b",
        r"\bexpress shipping\b",
        r"\bmultiple shipping\b",
        r"\bfulfilment\b",
        r"\bfulfillment\b",
        r"\bshipping regions\b",
        r"\bdelivery regions\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(0)
    return None


def _extract_growth_challenge(soup: BeautifulSoup) -> str | None:
    text = soup.get_text(" ", strip=True)
    patterns = (
        r"\b(?:rapid|fast|business)\s+growth\b",
        r"\b(?:scaling|expansion)\s+(?:our|the)?\s*business\b",
        r"\b(?:fulfilment|fulfillment|inventory|supply chain)\s+challenge\b",
        r"\boperational challenge\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(0)
    return None


def _deduplicate(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result
