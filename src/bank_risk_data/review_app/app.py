"""Streamlit interface for inspecting synthetic alert evidence."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from bank_risk_data.review_app.data import (
    ReviewDataError,
    ReviewDataSource,
    load_alert_evidence,
    load_alert_queue,
    load_related_loan_history,
)


def _filter_queue(queue: pd.DataFrame, severity: str, investigation: str) -> pd.DataFrame:
    filtered = queue
    if severity != "All":
        filtered = filtered[filtered["severity"] == severity]
    status = filtered["investigation_status"]
    if investigation == "Has investigation":
        filtered = filtered[status.notna()]
    elif investigation == "No investigation":
        filtered = filtered[status.isna()]
    elif investigation in {"Open", "In progress", "Closed"}:
        filtered = filtered[status == investigation]
    return filtered.reset_index(drop=True)


def _display_evidence(evidence: pd.Series) -> None:
    st.subheader("Alert and customer")
    left, right = st.columns(2)
    with left:
        st.write(f"**Alert:** {evidence['alert_id']}")
        st.write(f"**Category:** {evidence['alert_category']}")
        st.write(f"**Severity:** {evidence['severity']}")
        st.write(f"**Alert status:** {evidence['alert_status']}")
        st.write(f"**Description:** {evidence['alert_description']}")
    with right:
        st.write(f"**Customer:** {evidence['customer_id']}")
        st.write(f"**Segment:** {evidence['customer_segment']}")
        st.write(f"**Customer status:** {evidence['customer_status']}")
        st.write(f"**KYC status:** {evidence['kyc_status']}")
        st.write(f"**PEP flag:** {bool(evidence['pep_flag'])}")
        st.write(f"**Demo risk rating:** {evidence['customer_demo_risk_rating']}")
        st.caption("This risk rating is a synthetic demonstration field.")

    st.subheader("Triggering transaction")
    st.write(
        f"{evidence['transaction_timestamp']} · {evidence['transaction_type']} "
        f"({evidence['transaction_direction']}) · "
        f"£{float(evidence['amount']):,.2f} {evidence['currency']}"
    )
    st.write(
        f"Channel: {evidence['channel']} · Counterparty country: "
        f"{evidence['counterparty_country']} · Transaction ID: "
        f"{evidence['transaction_id']}"
    )

    st.subheader("Matched monitoring rule")
    st.write(f"**{evidence['rule_id']} — {evidence['rule_name']}**")
    st.write(evidence["rule_description"])
    st.caption(
        f"Related synthetic loans: {evidence['related_loan_count']} · "
        f"with a derived default: {evidence['related_defaulted_loan_count']}"
    )


def main() -> None:
    st.set_page_config(page_title="Synthetic Alert Review", layout="wide")
    st.title("Synthetic alert review")
    st.caption(
        "Read-only learning tool. The records are synthetic; authorised people "
        "make real risk and compliance decisions."
    )

    source = ReviewDataSource.from_environment()
    st.sidebar.caption(f"SQLite database: `{source.database_path}`")
    try:
        queue = load_alert_queue(source)
    except ReviewDataError as exc:
        st.error(f"Could not load the alert queue: {exc}")
        st.info(
            "Generate and curate the synthetic datasets, then load them into "
            "SQLite. Set BANK_RISK_DATABASE_PATH if the database is elsewhere."
        )
        return

    st.subheader(f"Alert queue ({len(queue):,} alerts)")
    severity_options = ["All", *sorted(queue["severity"].dropna().unique())]
    investigation_options = [
        "All",
        "Has investigation",
        "No investigation",
        "Open",
        "In progress",
        "Closed",
    ]
    severity_col, investigation_col = st.columns(2)
    with severity_col:
        selected_severity = st.selectbox("Severity", severity_options)
    with investigation_col:
        selected_investigation = st.selectbox(
            "Investigation", investigation_options
        )

    filtered = _filter_queue(queue, selected_severity, selected_investigation)
    st.dataframe(filtered, hide_index=True, use_container_width=True)
    if filtered.empty:
        st.info("No alerts match these filters.")
        return

    alert_id = st.selectbox("Inspect alert", filtered["alert_id"].tolist())
    try:
        evidence_rows = load_alert_evidence(source, alert_id)
    except ReviewDataError as exc:
        st.error(f"Could not load selected alert evidence: {exc}")
        return
    if evidence_rows.empty:
        st.warning("The selected alert has no linked evidence in the database.")
        return

    evidence = evidence_rows.iloc[0]
    _display_evidence(evidence)

    st.subheader("Related loan history")
    try:
        loan_history = load_related_loan_history(source, str(evidence["customer_id"]))
    except ReviewDataError as exc:
        st.error(f"Could not load related loan history: {exc}")
        return
    if loan_history.empty:
        st.info("This customer has no related loan records.")
    else:
        st.dataframe(loan_history, hide_index=True, use_container_width=True)


if __name__ == "__main__":
    main()
