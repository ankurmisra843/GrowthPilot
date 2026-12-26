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

    (
        add_tab,
        csv_tab,
        search_tab,
        records_tab,
        opportunity_tab,
        scores_tab,
    ) = st.tabs(
        [
            "Add store",
            "CSV import",
            "Search discovery",
            "Research records",
            "Opportunity report",
            "Lead scores",
        ]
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

    with opportunity_tab:
        st.subheader("Analytics opportunity report")
        records, api_error = _api_request(settings, "GET", "/research")
        if api_error:
            st.error(api_error)
        elif isinstance(records, list):
            record_ids = [record["id"] for record in records]
            if not record_ids:
                st.info("Research a store to generate an opportunity report.")
            else:
                selected_id = st.selectbox(
                    "Research record",
                    record_ids,
                    key="opportunity_record",
                )
                selected = next(
                    record for record in records if record["id"] == selected_id
                )
                report = selected.get("opportunity_report")
                indicators = selected.get("opportunity_indicators", [])

                if report is None:
                    st.warning(
                        "No report exists. Run research or enrichment for this record."
                    )
                else:
                    st.write(report["summary"])
                    st.caption(
                        f"Generated by {report['generated_by']} at "
                        f"{report['generated_at']}"
                    )

                    st.markdown("**Verified facts**")
                    st.json(report["verified_facts"])
                    st.markdown("**Reasonable observations**")
                    st.json(report["reasonable_observations"])
                    st.markdown("**AI-generated hypotheses**")
                    if report["ai_hypotheses"]:
                        st.json(report["ai_hypotheses"])
                    else:
                        st.caption("No AI-generated hypotheses were created.")
                    st.markdown("**Unknown information**")
                    st.json(report["unknown_information"])

                if indicators:
                    st.markdown("**Evidence-backed indicators**")
                    st.dataframe(
                        pd.DataFrame(indicators),
                        use_container_width=True,
                    )

    with scores_tab:
        st.subheader("Transparent lead qualification")
        status_filter = st.selectbox(
            "Research state",
            ["all", "scored", "insufficient_research"],
        )
        sort_score = st.selectbox("Sort by score", ["none", "desc", "asc"])
        min_score = st.number_input(
            "Minimum final score",
            min_value=0,
            max_value=100,
            value=0,
        )

        query_parts = [
            f"qualification_status={status_filter}",
            f"sort_score={sort_score}",
        ]
        if min_score > 0:
            query_parts.append(f"min_score={min_score}")
        records, api_error = _api_request(
            settings,
            "GET",
            "/research?" + "&".join(query_parts),
        )
        if api_error:
            st.error(api_error)
        elif isinstance(records, list):
            rows = []
            for record in records:
                score = record.get("lead_score")
                rows.append(
                    {
                        "ID": record["id"],
                        "Name": record["name"] or "Unknown",
                        "Domain": record["canonical_domain"],
                        "Score status": (
                            score["status"] if score else "insufficient_research"
                        ),
                        "Final score": (
                            score["final_score"] if score else "Insufficient"
                        ),
                        "Base score": score["base_score"] if score else None,
                        "Manual adjustment": (
                            score["manual_adjustment"] if score else None
                        ),
                    }
                )
            st.dataframe(pd.DataFrame(rows), use_container_width=True)

            record_ids = [record["id"] for record in records]
            if record_ids:
                selected_id = st.selectbox(
                    "Research record",
                    record_ids,
                    key="score_record",
                )
                selected = next(
                    record for record in records if record["id"] == selected_id
                )
                score = selected.get("lead_score")
                if score is None or score["status"] == "insufficient_research":
                    st.warning(
                        "This business is insufficiently researched. "
                        "Run research before qualification."
                    )
                else:
                    st.write(score["explanation"])
                    st.dataframe(
                        pd.DataFrame(score["components"]),
                        use_container_width=True,
                    )

                    with st.form("manual_score_adjustment"):
                        adjustment = st.number_input(
                            "Manual adjustment",
                            min_value=-100,
                            max_value=100,
                            value=0,
                        )
                        explanation = st.text_area("Explanation")
                        adjust = st.form_submit_button("Apply adjustment")
                    if adjust:
                        result, adjustment_error = _api_request(
                            settings,
                            "POST",
                            f"/research/{selected_id}/adjust-score",
                            {
                                "adjustment": adjustment,
                                "explanation": explanation,
                            },
                        )
                        if adjustment_error:
                            st.error(adjustment_error)
                        elif isinstance(result, dict):
                            st.success(f"Final score: {result['final_score']}")
                            st.rerun()
