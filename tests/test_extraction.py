from app.services.extraction import extract_research_profile

SHOPIFY_HTML = """
<html lang="en-US">
  <head>
    <meta property="og:site_name" content="Example Store">
    <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "Product",
        "category": "Shoes",
        "offers": {
          "price": "49.99",
          "priceCurrency": "USD"
        }
      }
    </script>
  </head>
  <body>
    <script src="https://cdn.shopify.com/s/files/theme.js"></script>
    <a href="/collections/shoes">Shoes</a>
    <a href="/pages/contact">Contact us</a>
    <a href="/pages/about">About us</a>
    <a href="/pages/shipping">Shipping</a>
    <a href="/pages/returns">Returns</a>
    <a href="https://instagram.com/example_store">Instagram</a>
    <a href="mailto:hello@example.com">Email</a>
  </body>
</html>
"""


def test_extracts_shopify_profile_with_evidence() -> None:
    profile = extract_research_profile(
        SHOPIFY_HTML,
        "https://example.com/",
        "example.com",
    )

    assert profile.store_name == "Example Store"
    assert profile.market == "US"
    assert profile.platform == "Shopify"
    assert profile.platform_confidence >= 0.9
    assert profile.currency == "USD"
    assert profile.visible_pricing == [{"price": "49.99", "currency": "USD"}]
    assert profile.public_email == "hello@example.com"
    assert profile.social_links == ["https://instagram.com/example_store"]
    assert profile.contact_page_url == "https://example.com/pages/contact"
    assert profile.about_page_url == "https://example.com/pages/about"
    assert profile.shipping_information == "Shipping"
    assert profile.returns_information == "Returns"
    assert profile.evidence
    assert all(item.source_url == "https://example.com/" for item in profile.evidence)


def test_missing_facts_remain_unknown() -> None:
    profile = extract_research_profile(
        "<html><head><title>Unknown Store</title></head><body></body></html>",
        "https://unknown.example/",
        "unknown.example",
    )

    assert profile.store_name == "Unknown Store"
    assert profile.platform == "unknown"
    assert profile.market is None
    assert profile.currency is None
    assert profile.public_email is None
    assert profile.product_categories == []


def test_extracts_phase_three_public_signals() -> None:
    html = """
    <html>
      <head>
        <meta property="og:locale" content="en_US">
        <link rel="alternate" hreflang="en-GB">
        <script src="https://www.googletagmanager.com/gtag/js"></script>
      </head>
      <body>
        <p>Save 20% off today with our special offer.</p>
        <p>Subscribe and save with a recurring purchase.</p>
        <p>International shipping and fulfilment are available.</p>
        <p>Rapid business growth has created an inventory challenge.</p>
      </body>
    </html>
    """

    profile = extract_research_profile(
        html,
        "https://example.com/",
        "example.com",
    )
    fields = {item.field_name: item.observed_value for item in profile.evidence}

    assert set(fields["market"].split(", ")) == {"US", "GB"}
    assert "promotions_visible" in fields
    assert "subscription_model_visible" in fields
    assert "advertising_activity" in fields
    assert "complex_shipping" in fields
    assert "growth_or_operational_challenge" in fields
