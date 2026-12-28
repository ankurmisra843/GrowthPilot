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
    timeout: float = 5.0
) -> tuple[dict[str, object] | list[object] | None, str | None]:
    try:
        with httpx.Client(timeout=timeout) as client:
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

    summary, summary_error = _api_request(settings, "GET", "/crm/summary")
    if summary_error:
        st.warning(summary_error)
    elif isinstance(summary, dict):
        metric_columns = st.columns(4)
        metrics = [
            ("Total stores", summary["total_stores"]),
            ("Researched", summary["stores_researched"]),
            ("Shopify", summary["shopify_stores"]),
            ("WooCommerce", summary["woocommerce_stores"]),
            ("Other platforms", summary["other_platforms"]),
            ("High potential", summary["high_potential_prospects"]),
            ("Failures", summary["research_failures"]),
            ("Pending", summary["pending_research"]),
        ]
        for index, (label, value) in enumerate(metrics):
            metric_columns[index % 4].metric(label, value)
        average = summary["average_qualification_score"]
        st.caption(
            "Average qualification score: "
            + (f"{average:.1f}" if average is not None else "Insufficient")
        )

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
        crm_tab,
        ai_tab,
    ) = st.tabs(
        [
            "Add store",
            "CSV import",
            "Search discovery",
            "Research records",
            "Opportunity report",
            "Lead scores",
            "CRM",
            "AI analysis",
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

    with crm_tab:
        st.subheader("Prospect CRM")
        all_records, all_error = _api_request(settings, "GET", "/research")
        if all_error:
            st.error(all_error)
        elif isinstance(all_records, list):
            platforms = ["all"] + sorted(
                {
                    record["profile"]["platform"]
                    for record in all_records
                    if record.get("profile")
                }
            )
            countries = ["all"] + sorted(
                {
                    record["profile"]["market"]
                    for record in all_records
                    if record.get("profile") and record["profile"].get("market")
                }
            )
            categories = ["all"] + sorted(
                {
                    category
                    for record in all_records
                    if record.get("profile")
                    for category in record["profile"].get(
                        "product_categories",
                        [],
                    )
                }
            )

            filter_columns = st.columns(4)
            search = filter_columns[0].text_input("Search name/domain")
            platform = filter_columns[1].selectbox("Platform", platforms)
            country = filter_columns[2].selectbox("Country", countries)
            category = filter_columns[3].selectbox("Category", categories)
            filter_columns = st.columns(4)
            research_status = filter_columns[0].selectbox(
                "Research status",
                ["all", "pending", "complete", "failed"],
            )
            score_filter = filter_columns[1].number_input(
                "Minimum score",
                min_value=0,
                max_value=100,
                value=0,
            )
            sort_date = filter_columns[2].selectbox(
                "Sort date",
                [
                    "discovery_desc",
                    "discovery_asc",
                    "research_desc",
                    "research_asc",
                ],
            )
            sort_score = filter_columns[3].selectbox(
                "Sort score",
                ["none", "desc", "asc"],
            )

            query = {
                "research_status": research_status,
                "sort_date": sort_date,
                "sort_score": sort_score,
            }
            if search:
                query["search"] = search
            if platform != "all":
                query["platform"] = platform
            if country != "all":
                query["country"] = country
            if category != "all":
                query["category"] = category
            if score_filter > 0:
                query["min_score"] = score_filter

            records, records_error = _api_request(
                settings,
                "GET",
                "/research?" + str(httpx.QueryParams(query)),
            )
            if records_error:
                st.error(records_error)
            elif isinstance(records, list):
                rows = []
                for record in records:
                    profile = record.get("profile") or {}
                    score = record.get("lead_score") or {}
                    rows.append(
                        {
                            "ID": record["id"],
                            "Name": record["name"] or "Unknown",
                            "Domain": record["canonical_domain"],
                            "Platform": profile.get("platform", "Unknown"),
                            "Country": profile.get("market") or "Unknown",
                            "Status": record["status"],
                            "Score": score.get("final_score", "Insufficient"),
                            "Discovered": record["created_at"],
                            "Researched": profile.get("last_researched_at"),
                        }
                    )
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

                try:
                    csv_response = httpx.get(
                        f"{settings.api_base_url}/research/export",
                        timeout=5.0,
                    )
                    csv_response.raise_for_status()
                    st.download_button(
                        "Export prospects to CSV",
                        csv_response.content,
                        file_name="growthpilot-prospects.csv",
                        mime="text/csv",
                    )
                except httpx.RequestError as exc:
                    st.warning(f"CSV export unavailable: {exc}")

                record_ids = [record["id"] for record in records]
                if record_ids:
                    selected_id = st.selectbox(
                        "Prospect",
                        record_ids,
                        key="crm_record",
                    )
                    selected = next(
                        record for record in records if record["id"] == selected_id
                    )
                    profile = selected.get("profile") or {}

                    st.markdown("### Prospect detail")
                    detail_columns = st.columns(2)
                    detail_columns[0].write(
                        f"**Store:** {selected['name'] or 'Unknown'}"
                    )
                    detail_columns[0].write(
                        f"**Domain:** {selected['canonical_domain']}"
                    )
                    detail_columns[0].write(
                        f"**Platform:** {profile.get('platform', 'Unknown')}"
                    )
                    detail_columns[0].write(
                        f"**Market:** {profile.get('market') or 'Unknown'}"
                    )
                    detail_columns[1].write(f"**Status:** {selected['status']}")
                    detail_columns[1].write(
                        f"**Categories:** "
                        f"{', '.join(profile.get('product_categories', []))}"
                    )
                    detail_columns[1].write(
                        f"**Catalogue:** "
                        f"{profile.get('approximate_catalogue_size') or 'Unknown'}"
                    )
                    detail_columns[1].write(
                        f"**Public email:** {profile.get('public_email') or 'Unknown'}"
                    )

                    if selected.get("opportunity_report"):
                        st.markdown("**Analytics opportunity**")
                        st.write(selected["opportunity_report"]["summary"])
                    if selected.get("lead_score"):
                        st.markdown("**Lead score**")
                        st.write(selected["lead_score"]["explanation"])
                        st.dataframe(
                            pd.DataFrame(selected["lead_score"]["components"]),
                            use_container_width=True,
                        )
                    if selected.get("evidence"):
                        st.markdown("**Evidence**")
                        st.dataframe(
                            pd.DataFrame(selected["evidence"]),
                            use_container_width=True,
                        )

                    with st.expander("Edit research information"):
                        with st.form("edit_prospect"):
                            edit_name = st.text_input(
                                "Store name",
                                value=profile.get("store_name") or "",
                            )
                            edit_market = st.text_input(
                                "Country/market",
                                value=profile.get("market") or "",
                            )
                            edit_platform = st.text_input(
                                "Platform",
                                value=profile.get("platform") or "unknown",
                            )
                            edit_categories = st.text_input(
                                "Categories (comma separated)",
                                value=", ".join(profile.get("product_categories", [])),
                            )
                            edit_email = st.text_input(
                                "Public email",
                                value=profile.get("public_email") or "",
                            )
                            save = st.form_submit_button("Save changes")
                        if save:
                            payload = {
                                "store_name": edit_name or None,
                                "market": edit_market or None,
                                "platform": edit_platform or "unknown",
                                "product_categories": [
                                    item.strip()
                                    for item in edit_categories.split(",")
                                    if item.strip()
                                ],
                                "public_email": edit_email or None,
                            }
                            result, edit_error = _api_request(
                                settings,
                                "PATCH",
                                f"/research/{selected_id}",
                                payload,
                            )
                            if edit_error:
                                st.error(edit_error)
                            elif isinstance(result, dict):
                                st.success("Research information updated.")
                                st.rerun()

                    with st.expander("Notes"):
                        note_text = st.text_area("Add note")
                        if st.button("Add note"):
                            result, note_error = _api_request(
                                settings,
                                "POST",
                                f"/research/{selected_id}/notes",
                                {"note": note_text},
                            )
                            if note_error:
                                st.error(note_error)
                            elif isinstance(result, dict):
                                st.success("Note added.")
                                st.rerun()
                        if selected.get("notes"):
                            st.dataframe(
                                pd.DataFrame(selected["notes"]),
                                use_container_width=True,
                            )

                    with st.expander("Research history"):
                        if selected.get("history"):
                            st.dataframe(
                                pd.DataFrame(selected["history"]),
                                use_container_width=True,
                            )
                        else:
                            st.caption("No research history recorded.")

                    confirm_delete = st.checkbox(
                        "Confirm deletion",
                        key=f"delete_{selected_id}",
                    )
                    if confirm_delete and st.button("Delete prospect"):
                        _, delete_error = _api_request(
                            settings,
                            "DELETE",
                            f"/research/{selected_id}",
                        )
                        if delete_error:
                            st.error(delete_error)
                        else:
                            st.success("Prospect deleted.")
                            st.rerun()

    with ai_tab:
        st.subheader("Optional AI research enhancement")
        st.caption("AI is opt-in and never changes deterministic extraction or scores.")
        records, api_error = _api_request(settings, "GET", "/research")
        if api_error:
            st.error(api_error)
        elif isinstance(records, list):
            complete_records = [
                record for record in records if record["status"] == "complete"
            ]
            if not complete_records:
                st.info("Complete a research record before running AI analysis.")
            else:
                selected_id = st.selectbox(
                    "Research record",
                    [record["id"] for record in complete_records],
                    key="ai_record",
                )
                force_refresh = st.checkbox(
                    "Force a new OpenRouter call",
                    value=False,
                )
                if st.button("Run AI analysis"):
                    refresh_query = "?force_refresh=true" if force_refresh else ""
                    result, ai_error = _api_request(
                        settings,
                        "POST",
                        f"/research/{selected_id}/ai-analysis{refresh_query}",
                        timeout=settings.openrouter_timeout_seconds + 5.0,
                    )
                    if ai_error:
                        st.error(ai_error)
                    elif isinstance(result, dict):
                        st.success(
                            f"AI analysis ready "
                            f"(cached: {'yes' if result['cached'] else 'no'})"
                        )
                        st.markdown("**Research summary**")
                        st.write(result["research_summary"])
                        st.markdown("**Analytics opportunity analysis**")
                        st.write(result["analytics_opportunity_analysis"])
                        st.markdown("**Research report**")
                        st.write(result["research_report"])
                        st.markdown("**AI hypotheses**")
                        if result["hypotheses"]:
                            st.json(result["hypotheses"])
                        else:
                            st.caption("No AI hypotheses were generated.")
                        st.markdown("**Unknown information**")
                        st.json(result["unknown_information"])
