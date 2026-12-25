import httpx
import streamlit as st

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.providers.openrouter import OpenRouterProvider


def render_dashboard() -> None:
    """Render the local research dashboard."""

    settings = get_settings()
    configure_logging(settings.log_level)

    st.set_page_config(page_title=settings.app_name, page_icon="GP", layout="wide")
    st.title(settings.app_name)
    st.caption("Local-first ecommerce research workspace")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("API status")
        try:
            with httpx.Client(timeout=2.0) as client:
                response = client.get(f"{settings.api_base_url}/health")
            if response.status_code == 200:
                payload = response.json()
                st.success(f"API: {payload['status']}")
                st.write(f"Database: {payload['database']}")
            else:
                st.error(f"API returned HTTP {response.status_code}")
        except httpx.RequestError as exc:
            st.warning(f"API unavailable: {exc}")

    with col2:
        st.subheader("Configuration")
        provider = OpenRouterProvider(settings)
        st.write(f"Environment: {settings.app_env}")
        st.write(
            "OpenRouter: "
            + ("enabled" if provider.enabled else "disabled (no API key)")
        )
        st.write(f"Database: {settings.database_url}")

    st.divider()
    st.info(
        "Phase 1 provides the local foundation. Research and prospect "
        "workflows will be added after this workflow is proven."
    )
