"""Executive Streamlit dashboard for the P2P & Working Capital Intelligence Pipeline.

Queries exclusively from the ``gold`` schema inside DuckDB
(``warehouse/p2p_analytics.duckdb``) and supports dynamic Light/Dark themes.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DUCKDB_PATH = PROJECT_ROOT / "warehouse" / "p2p_analytics.duckdb"

st.set_page_config(
    page_title="P2P & Working Capital Intelligence",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


def apply_theme(dark_mode: bool) -> dict[str, str]:
    """Inject clean executive CSS for light or dark mode and return palette tokens."""
    if dark_mode:
        palette = {
            "bg": "#0B1120",
            "surface": "#111827",
            "border": "#1F2937",
            "text": "#F3F4F6",
            "muted": "#9CA3AF",
            "accent": "#38BDF8",
            "danger": "#F87171",
            "warning": "#FBBF24",
            "success": "#34D399",
            "plotly_template": "plotly_dark",
        }
    else:
        palette = {
            "bg": "#F8FAFC",
            "surface": "#FFFFFF",
            "border": "#E2E8F0",
            "text": "#0F172A",
            "muted": "#64748B",
            "accent": "#0284C7",
            "danger": "#DC2626",
            "warning": "#D97706",
            "success": "#059669",
            "plotly_template": "plotly_white",
        }

    st.markdown(
        f"""
        <style>
            .stApp {{
                background-color: {palette["bg"]};
                color: {palette["text"]};
            }}
            [data-testid="stSidebar"] {{
                background-color: {palette["surface"]};
                border-right: 1px solid {palette["border"]};
            }}
            .kpi-card {{
                background-color: {palette["surface"]};
                border: 1px solid {palette["border"]};
                border-radius: 12px;
                padding: 18px 20px;
                margin-bottom: 12px;
            }}
            .kpi-label {{
                font-size: 0.78rem;
                font-weight: 600;
                letter-spacing: 0.04em;
                text-transform: uppercase;
                color: {palette["muted"]};
                margin-bottom: 6px;
            }}
            .kpi-value {{
                font-size: 1.7rem;
                font-weight: 700;
                color: {palette["text"]};
                line-height: 1.2;
            }}
            .kpi-sub {{
                font-size: 0.8rem;
                color: {palette["muted"]};
                margin-top: 4px;
            }}
            .page-title {{
                font-size: 1.75rem;
                font-weight: 700;
                color: {palette["text"]};
                margin-bottom: 2px;
            }}
            .page-subtitle {{
                font-size: 0.95rem;
                color: {palette["muted"]};
                margin-bottom: 18px;
            }}
            h2, h3, p, label, span {{
                color: {palette["text"]};
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )
    return palette


@st.cache_data(ttl=300)
def load_gold_tables() -> dict[str, pd.DataFrame]:
    """Load all Gold mart tables from DuckDB in read-only mode."""
    if not DUCKDB_PATH.exists():
        raise FileNotFoundError(
            f"Warehouse database not found at {DUCKDB_PATH}. "
            "Run ingestion and dbt build first."
        )
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as conn:
        return {
            "three_way_match": conn.execute("SELECT * FROM gold.fct_three_way_match").df(),
            "duplicates": conn.execute("SELECT * FROM gold.fct_duplicate_invoices").df(),
            "working_capital": conn.execute("SELECT * FROM gold.fct_working_capital_kpis").df(),
            "scorecard": conn.execute("SELECT * FROM gold.dim_vendor_scorecard").df(),
        }


def fmt_currency(value: float) -> str:
    """Format dollar values compactly for executive KPI cards."""
    if abs(value) >= 1_000_000:
        return f"${value / 1_000_000:,.2f}M"
    if abs(value) >= 1_000:
        return f"${value:,.0f}"
    return f"${value:,.2f}"


def render_kpi_card(label: str, value: str, subtitle: str) -> None:
    """Render a minimalist KPI summary card."""
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    """Render the executive P2P & Working Capital dashboard."""
    with st.sidebar:
        st.markdown("### Appearance")
        dark_mode = st.toggle("Dark Mode", value=False)
        st.divider()

    palette = apply_theme(dark_mode)

    try:
        data = load_gold_tables()
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.stop()

    match_df = data["three_way_match"].copy()
    dup_df = data["duplicates"].copy()
    wc_df = data["working_capital"].copy()
    scorecard_df = data["scorecard"].copy()

    match_df["invoice_month"] = pd.to_datetime(match_df["invoice_month"])
    dup_df["invoice_month"] = pd.to_datetime(dup_df["invoice_month"])
    wc_df["kpi_month"] = pd.to_datetime(wc_df["kpi_month"])

    # Sidebar global filters
    with st.sidebar:
        st.markdown("### Filters")
        all_categories = sorted(match_df["category"].dropna().unique().tolist())
        selected_categories = st.multiselect(
            "Vendor Category",
            options=all_categories,
            default=all_categories,
        )

        available_vendors = sorted(
            match_df.loc[match_df["category"].isin(selected_categories), "vendor_name"]
            .dropna()
            .unique()
            .tolist()
        )
        selected_vendors = st.multiselect(
            "Vendor Name (optional)",
            options=available_vendors,
            default=[],
            placeholder="All vendors",
        )

        min_month = match_df["invoice_month"].min().date()
        max_month = match_df["invoice_month"].max().date()
        date_range = st.date_input(
            "Invoice Month Range",
            value=(min_month, max_month),
            min_value=min_month,
            max_value=max_month,
        )

        st.divider()
        st.caption("Source: DuckDB `gold` schema (dbt-duckdb)")

    # Apply filters safely
    start_dt = pd.to_datetime(date_range[0] if isinstance(date_range, (list, tuple)) else date_range)
    end_dt = pd.to_datetime(
        date_range[1] if isinstance(date_range, (list, tuple)) and len(date_range) > 1 else max_month
    )

    f_match = match_df[
        match_df["category"].isin(selected_categories)
        & match_df["invoice_month"].between(start_dt, end_dt)
    ]
    f_dup = dup_df[
        dup_df["category"].isin(selected_categories)
        & dup_df["invoice_month"].between(start_dt, end_dt)
    ]
    f_wc = wc_df[
        wc_df["category"].isin(selected_categories)
        & wc_df["kpi_month"].between(start_dt, end_dt)
    ]
    f_score = scorecard_df[scorecard_df["category"].isin(selected_categories)]

    if selected_vendors:
        f_match = f_match[f_match["vendor_name"].isin(selected_vendors)]
        f_dup = f_dup[f_dup["vendor_name"].isin(selected_vendors)]
        f_wc = f_wc[f_wc["vendor_name"].isin(selected_vendors)]
        f_score = f_score[f_score["vendor_name"].isin(selected_vendors)]

    # Header
    st.markdown(
        '<div class="page-title">Procure-to-Pay &amp; Working Capital Intelligence</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="page-subtitle">'
        "Executive monitoring of 3-way match exceptions, duplicate billing risk, "
        "maverick spend, and Days Payable Outstanding (DPO)."
        "</div>",
        unsafe_allow_html=True,
    )

    # Top KPI Row
    total_spend = float(f_match["invoice_total_amount"].sum())
    exception_df = f_match[f_match["match_status"] != "exact_match"]
    exception_value = float(exception_df["at_risk_amount"].sum())
    exception_pct = (len(exception_df) / len(f_match) * 100.0) if len(f_match) else 0.0
    duplicate_exposure = float(f_dup["duplicate_exposure_amount"].sum())
    avg_dpo = float(f_wc["avg_dpo_days"].mean()) if f_wc["avg_dpo_days"].notna().any() else 0.0

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Total Spend", fmt_currency(total_spend), f"{len(f_match):,} invoices")
    with k2:
        render_kpi_card(
            "3-Way Match Exception Value",
            fmt_currency(exception_value),
            f"{len(exception_df):,} flagged ({exception_pct:.1f}%)",
        )
    with k3:
        render_kpi_card(
            "Potential Duplicate Exposure",
            fmt_currency(duplicate_exposure),
            f"{len(f_dup):,} suspected duplicate pairs",
        )
    with k4:
        missed_disc_total = float(f_wc["missed_discount_dollars"].sum())
        render_kpi_card(
            "Average DPO",
            f"{avg_dpo:.1f} days",
            f"Missed discounts: {fmt_currency(missed_disc_total)}",
        )

    tab1, tab2, tab3 = st.tabs(
        [
            "3-Way Match Exceptions",
            "Duplicate & Maverick Spend Audit",
            "Working Capital & Vendor Scorecard",
        ]
    )

    # Tab 1: 3-Way Match Exceptions
    with tab1:
        col_f1, col_f2 = st.columns([2, 1])
        variance_options = [
            "qty_variance",
            "price_variance",
            "qty_and_price_variance",
            "maverick_spend",
        ]
        with col_f1:
            selected_variances = st.multiselect(
                "Variance Type",
                options=variance_options,
                default=variance_options,
            )
        with col_f2:
            min_risk = st.number_input("Minimum At-Risk Amount ($)", min_value=0.0, value=0.0, step=100.0)

        filtered_exc = exception_df[
            exception_df["match_status"].isin(selected_variances)
            & (exception_df["at_risk_amount"] >= min_risk)
        ].sort_values("at_risk_amount", ascending=False)

        c_left, c_right = st.columns([1.2, 1])
        with c_left:
            if not filtered_exc.empty:
                by_status = (
                    filtered_exc.groupby("match_status", as_index=False)["at_risk_amount"]
                    .sum()
                    .sort_values("at_risk_amount", ascending=False)
                )
                fig_status = px.bar(
                    by_status,
                    x="match_status",
                    y="at_risk_amount",
                    color="match_status",
                    title="At-Risk Dollars by Variance Type",
                    labels={"match_status": "Variance Type", "at_risk_amount": "At-Risk ($)"},
                    template=palette["plotly_template"],
                    color_discrete_sequence=[
                        palette["danger"],
                        palette["warning"],
                        palette["accent"],
                        "#8B5CF6",
                    ],
                )
                fig_status.update_layout(showlegend=False, margin=dict(t=45, b=20, l=20, r=20))
                st.plotly_chart(fig_status, use_container_width=True)
            else:
                st.info("No 3-way match exceptions match the current filters.")

        with c_right:
            if not filtered_exc.empty:
                top_v = (
                    filtered_exc.groupby("vendor_name", as_index=False)["at_risk_amount"]
                    .sum()
                    .nlargest(10, "at_risk_amount")
                    .sort_values("at_risk_amount", ascending=True)
                )
                fig_vendor = px.bar(
                    top_v,
                    x="at_risk_amount",
                    y="vendor_name",
                    orientation="h",
                    title="Top 10 Vendors by Exception Exposure",
                    labels={"at_risk_amount": "At-Risk ($)", "vendor_name": ""},
                    template=palette["plotly_template"],
                    color_discrete_sequence=[palette["accent"]],
                )
                fig_vendor.update_layout(margin=dict(t=45, b=20, l=20, r=20))
                st.plotly_chart(fig_vendor, use_container_width=True)

        display_cols = [
            "invoice_id",
            "po_id",
            "vendor_name",
            "category",
            "invoice_date",
            "match_status",
            "received_qty",
            "billed_qty",
            "po_unit_price",
            "billed_unit_price",
            "price_variance_pct",
            "invoice_total_amount",
            "at_risk_amount",
        ]
        st.markdown(f"**Flagged Invoices ({len(filtered_exc):,})**")
        csv_bytes = filtered_exc[display_cols].to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Export Flagged Invoices (CSV)",
            data=csv_bytes,
            file_name="p2p_three_way_match_exceptions.csv",
            mime="text/csv",
        )
        st.dataframe(filtered_exc[display_cols], use_container_width=True, hide_index=True)

    # Tab 2: Duplicate & Maverick Spend Audit
    with tab2:
        col_d1, col_d2 = st.columns(2)
        maverick_df = f_match[f_match["match_status"] == "maverick_spend"].sort_values(
            "invoice_total_amount", ascending=False
        )

        with col_d1:
            st.markdown(f"#### Suspected Duplicate Invoices ({len(f_dup):,})")
            if not f_dup.empty:
                dup_cols = [
                    "invoice_id",
                    "suspected_original_invoice_id",
                    "vendor_name",
                    "original_invoice_date",
                    "invoice_date",
                    "days_apart",
                    "duplicate_exposure_amount",
                    "duplicate_reason",
                ]
                st.dataframe(
                    f_dup[dup_cols].sort_values("duplicate_exposure_amount", ascending=False),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("No suspected duplicate invoices in the selected window.")

        with col_d2:
            st.markdown(f"#### Maverick Spend — Non-PO Invoices ({len(maverick_df):,})")
            if not maverick_df.empty:
                mav_cols = [
                    "invoice_id",
                    "vendor_name",
                    "category",
                    "invoice_date",
                    "billed_qty",
                    "billed_unit_price",
                    "invoice_total_amount",
                ]
                st.dataframe(maverick_df[mav_cols], use_container_width=True, hide_index=True)
            else:
                st.info("No maverick spend invoices in the selected window.")

        if not f_dup.empty or not maverick_df.empty:
            st.divider()
            c_a1, c_a2 = st.columns(2)
            with c_a1:
                if not f_dup.empty:
                    dup_by_cat = (
                        f_dup.groupby("category", as_index=False)["duplicate_exposure_amount"]
                        .sum()
                        .sort_values("duplicate_exposure_amount", ascending=False)
                    )
                    fig_dup_cat = px.bar(
                        dup_by_cat,
                        x="category",
                        y="duplicate_exposure_amount",
                        title="Duplicate Exposure by Category",
                        labels={"category": "Category", "duplicate_exposure_amount": "Exposure ($)"},
                        template=palette["plotly_template"],
                        color_discrete_sequence=[palette["danger"]],
                    )
                    fig_dup_cat.update_layout(margin=dict(t=45, b=20, l=20, r=20))
                    st.plotly_chart(fig_dup_cat, use_container_width=True)
            with c_a2:
                if not maverick_df.empty:
                    mav_by_cat = (
                        maverick_df.groupby("category", as_index=False)["invoice_total_amount"]
                        .sum()
                        .sort_values("invoice_total_amount", ascending=False)
                    )
                    fig_mav_cat = px.bar(
                        mav_by_cat,
                        x="category",
                        y="invoice_total_amount",
                        title="Maverick Spend by Category",
                        labels={"category": "Category", "invoice_total_amount": "Spend ($)"},
                        template=palette["plotly_template"],
                        color_discrete_sequence=[palette["warning"]],
                    )
                    fig_mav_cat.update_layout(margin=dict(t=45, b=20, l=20, r=20))
                    st.plotly_chart(fig_mav_cat, use_container_width=True)

    # Tab 3: Working Capital & Vendor Scorecard
    with tab3:
        if not f_wc.empty:
            monthly_wc = (
                f_wc.groupby("kpi_month", as_index=False)
                .agg(
                    avg_dpo_days=("avg_dpo_days", "mean"),
                    missed_discount_dollars=("missed_discount_dollars", "sum"),
                    captured_discount_dollars=("captured_discount_dollars", "sum"),
                    on_time_payment_rate_pct=("on_time_payment_rate_pct", "mean"),
                )
                .sort_values("kpi_month")
            )

            w_left, w_right = st.columns(2)
            with w_left:
                fig_dpo = go.Figure()
                fig_dpo.add_trace(
                    go.Scatter(
                        x=monthly_wc["kpi_month"],
                        y=monthly_wc["avg_dpo_days"],
                        mode="lines+markers",
                        name="Avg DPO (days)",
                        line=dict(color=palette["accent"], width=3),
                    )
                )
                fig_dpo.update_layout(
                    title="Monthly Average DPO Trend",
                    xaxis_title="Month",
                    yaxis_title="Days Payable Outstanding",
                    template=palette["plotly_template"],
                    margin=dict(t=45, b=20, l=20, r=20),
                )
                st.plotly_chart(fig_dpo, use_container_width=True)

            with w_right:
                fig_disc = px.bar(
                    monthly_wc.melt(
                        id_vars="kpi_month",
                        value_vars=["captured_discount_dollars", "missed_discount_dollars"],
                        var_name="discount_type",
                        value_name="dollars",
                    ),
                    x="kpi_month",
                    y="dollars",
                    color="discount_type",
                    barmode="group",
                    title="Early-Payment Discounts: Captured vs. Missed ($)",
                    labels={"kpi_month": "Month", "dollars": "USD ($)", "discount_type": ""},
                    template=palette["plotly_template"],
                    color_discrete_map={
                        "captured_discount_dollars": palette["success"],
                        "missed_discount_dollars": palette["danger"],
                    },
                )
                fig_disc.update_layout(margin=dict(t=45, b=20, l=20, r=20))
                st.plotly_chart(fig_disc, use_container_width=True)

        st.markdown("#### Vendor Reliability Scorecard")
        score_cols = [
            "vendor_id",
            "vendor_name",
            "category",
            "country",
            "risk_tier",
            "reliability_score",
            "delivery_accuracy_pct",
            "billing_accuracy_pct",
            "on_time_payment_rate_pct",
            "total_spend_amount",
            "total_at_risk_amount",
            "suspected_duplicate_count",
            "missed_discount_dollars",
        ]
        st.dataframe(
            f_score[score_cols].sort_values("reliability_score", ascending=True),
            use_container_width=True,
            hide_index=True,
        )


if __name__ == "__main__":
    main()
