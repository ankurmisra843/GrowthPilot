import httpx
import pandas as pd
import streamlit as st

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.providers.openrouter import OpenRouterProvider


def _api_request(
    settings: object,
    method: str,
    path: str,
    payload: dict[str, object] | None = None,
) -> tuple[dict[str, object] | list[object] | None, str | None]:
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.request(
                method,
                f"{settings.api_base_url}{path}",
                json=payload,
            )
    except httpx.RequestError as exc:
        return None, f"API unavailable: {exc}"

    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        return None, f"API returned HTTP {response.status_code}: {detail}"
    try:
        return response.json(), None
    except ValueError:
        return None, "API returned invalid JSON"


def render_dashboard() -> None:
    """Render the local research dashboard."""

    settings = get_settings()
    configure_logging(settings.log_level)

    st.set_page_config(page_title=settings.app_name, page_icon="GP", layout="wide")
    st.title(settings.app_name)
    st.caption("Local-first ecommerce research workspace")

    health, error = _api_request(settings, "GET", "/health")
    if error:
        st.warning(error)
    elif isinstance(health, dict):
        st.success(f"API: {health['status']} | Database: {health['database']}")

    provider = OpenRouterProvider(settings)
    st.caption(
        f"Environment: {settings.app_env} | "
        f"OpenRouter: {'enabled' if provider.enabled else 'disabled'}"
    )

    add_tab, csv_tab, search_tab, records_tab = st.tabs(
        ["Add store", "CSV import", "Search discovery", "Research records"]
    )

    with add_tab:
        st.subheader("Manual store research")
        with st.form("manual_store"):
            url = st.text_input("Store URL")
            name = st.text_input("Prospect name (optional)")
            submitted = st.form_submit_button("Create and research")
        if submitted:
            payload = {"url": url, "name": name or None, "research_now": True}
            result, api_error = _api_request(
                settings,
                "POST",
                "/research",
                payload,
            )
            if api_error:
                st.error(api_error)
            elif isinstance(result, dict):
                record = result["record"]
                status = record["status"]
                if result["duplicate"]:
                    st.info("A record already exists for this domain.")
                elif status == "complete":
                    st.success("Research completed.")
                else:
                    st.error(f"Research failed: {record['profile']['error_message']}")

    with csv_tab:
        st.subheader("Bulk CSV import")
        uploaded = st.file_uploader("Upload CSV", type=["csv"])
        if uploaded:
            frame = pd.read_csv(uploaded)
            url_column = st.selectbox("URL column", frame.columns)
            name_columns = ["(none)", *frame.columns]
            name_column = st.selectbox("Name column", name_columns)
            if st.button("Import and research"):
                prospects = []
                for _, row in frame.iterrows():
                    name = None
                    if name_column != "(none)":
                        name = str(row[name_column]).strip()
                    prospects.append(
                        {
                            "url": str(row[url_column]).strip(),
                            "name": name or None,
                            "research_now": True,
                        }
                    )
                result, api_error = _api_request(
                    settings,
                    "POST",
                    "/research/import",
                    {"prospects": prospects},
                )
                if api_error:
                    st.error(api_error)
                elif isinstance(result, dict):
                    st.success(
                        f"Created {result['created']} | "
                        f"Duplicates {result['duplicates']} | "
                        f"Failed {result['failed']}"
                    )
                    if result["errors"]:
                        st.json(result["errors"])

    with search_tab:
        st.subheader("Permitted search discovery")
        query = st.text_input("Search query")
        limit = st.slider("Result limit", 1, 10, 5)
        if st.button("Search"):
            result, api_error = _api_request(
                settings,
                "POST",
                "/research/discover",
                {"query": query, "limit": limit},
            )
            if api_error:
                st.warning(api_error)
            elif isinstance(result, dict):
                st.session_state["search_results"] = result["results"]

        search_results = st.session_state.get("search_results", [])
        selected_urls: list[str] = []
        for index, item in enumerate(search_results):
            checked = st.checkbox(
                f"{item['title']} — {item['url']}",
                key=f"search_{index}",
            )
            if checked:
                selected_urls.append(item["url"])
            st.caption(item["description"])

        if selected_urls and st.button("Add selected stores"):
            prospects = [
                {"url": url, "name": None, "research_now": True}
                for url in selected_urls
            ]
            result, api_error = _api_request(
                settings,
                "POST",
                "/research/import",
                {"prospects": prospects},
            )
            if api_error:
                st.error(api_error)
            elif isinstance(result, dict):
                st.success(
                    f"Created {result['created']} | "
                    f"Duplicates {result['duplicates']} | "
                    f"Failed {result['failed']}"
                )

    with records_tab:
        st.subheader("Research database")
        records, api_error = _api_request(settings, "GET", "/research")
        if api_error:
            st.error(api_error)
        elif isinstance(records, list):
            rows = []
            for record in records:
                profile = record.get("profile") or {}
                rows.append(
                    {
                        "ID": record["id"],
                        "Name": record["name"] or "Unknown",
                        "Domain": record["canonical_domain"],
                        "Status": record["status"],
                        "Platform": profile.get("platform", "Unknown"),
                        "Last researched": profile.get("last_researched_at"),
                    }
                )
            st.dataframe(pd.DataFrame(rows), use_container_width=True)

            record_ids = [record["id"] for record in records]
            if record_ids:
                selected_id = st.selectbox("Record ID", record_ids)
                selected = next(
                    record for record in records if record["id"] == selected_id
                )
                if st.button("Run or retry research"):
                    result, run_error = _api_request(
                        settings,
                        "POST",
                        f"/research/{selected_id}/run",
                    )
                    if run_error:
                        st.error(run_error)
                    elif isinstance(result, dict):
                        st.success(f"Status: {result['status']}")
                        st.rerun()

                if selected["profile"]:
                    st.json(selected["profile"])
                if selected["evidence"]:
                    st.dataframe(
                        pd.DataFrame(selected["evidence"]),
                        use_container_width=True,
                    )
