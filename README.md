# Procure-to-Pay (P2P) & Working Capital Intelligence Pipeline

![CI Pipeline](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=github-actions&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/Warehouse-DuckDB-FFF000?logo=duckdb&logoColor=black)
![dbt](https://img.shields.io/badge/Transform-dbt--duckdb-FF694B?logo=dbt&logoColor=white)
![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)

An end-to-end, production-grade **analytics engineering portfolio project** that translates real-world **ERP Procure-to-Pay (P2P)** controls into a modern, zero-infrastructure lakehouse pipeline using **Python, DuckDB, dbt-duckdb (Medallion Architecture), Streamlit, pytest, and GitHub Actions**.

> **Design Principle:** Uses universal business naming (`purchase_orders`, `goods_receipts`, `vendor_invoices`, `vendor_payments`) instead of vendor-specific ERP table codes, keeping the data model portable across SAP, Oracle, NetSuite, and Dynamics ecosystems.

---

## Architecture

```mermaid
flowchart LR
    A["Synthetic ERP Generator<br/>src/generate_erp_data.py"] -->|"Messy CSVs (data/raw/)"| B["Bronze Ingestion<br/>src/ingest_bronze.py"]
    B -->|"SHA-256 _row_hash idempotency<br/>_ingested_at, _source_file"| C[("DuckDB<br/>bronze schema")]
    C -->|"dbt sources + freshness"| D["Silver Layer (Views)<br/>Standardize • Deduplicate • Cast"]
    D -->|"dbt transformations"| E["Gold Layer (Tables)<br/>Star & Fact Business Marts"]
    E -->|"Read-only SQL (gold only)"| F["Streamlit Executive UI<br/>app/dashboard.py"]
    G["GitHub Actions CI/CD<br/>Push • PR • Daily Cron"] -.->|"Automates"| A
    G -.->|"Automates"| B
    G -.->|"Runs dbt build & freshness"| E
    G -.->|"Runs pytest"| H["Unit & Data Quality Tests"]
```

---

## Business Problem

Finance and Procurement teams routinely lose **1–3% of total addressable spend** to preventable AP leakage:
- **3-Way Match Failures:** Paying invoices where billed quantity exceeds goods received or billed unit price exceeds PO price beyond tolerance (>2%).
- **Duplicate Billings:** Identical vendor invoices resubmitted within a 0–3 day window under different invoice IDs.
- **Maverick Spend:** Off-contract invoices submitted without an approved Purchase Order (`po_id IS NULL`).
- **Missed Early-Payment Discounts:** Failing to capture 1–3% net-10 discounts when liquidity is available, directly eroding working capital performance.

This pipeline automatically ingests raw ERP transactions, enforces idempotency and data quality gates, isolates financial exposure in Gold marts, and surfaces actionable root causes in an executive dashboard.

---

## Key Insights (Seeded 12-Month Run)

Running the default reproducible dataset (`seed=42`, **50 vendors**, **5,200 POs**, **5,322 deduplicated invoices**, **\$120.87M total spend**) surfaces:

| Metric | Value | Notes |
| --- | ---: | --- |
| **3-Way Match Straight-Through Rate** | **87.1%** | 4,635 of 5,322 invoices matched exactly |
| **Total Exception Exposure (`at_risk_amount`)** | **\$2.44M** | 687 flagged invoices across 4 exception types |
| — Quantity Variance (`billed_qty > received_qty`) | **\$857.3K** | 261 invoices |
| — Maverick Spend (`po_id IS NULL`) | **\$702.1K** | 156 off-contract invoices |
| — Price Variance (`> 2%` over PO unit price) | **\$451.3K** | 193 invoices |
| — Combined Qty & Price Variance | **\$426.5K** | 77 invoices |
| **Potential Duplicate Exposure** | **\$2.96M** | 125 suspected pairs detected via `LAG()` window |
| **Average DPO** | **32.0 days** | 52.1% on-time payment rate |
| **Early-Pay Discounts Captured vs. Missed** | **\$282.9K / \$627.9K** | Clear working capital optimization upside |
| **Vendor Risk Tier Distribution** | **39 Low / 9 Med / 2 High** | Composite delivery, billing & duplicate score |

---

## Medallion Data Model

| Layer | Schema / Materialization | Models | Purpose |
| --- | --- | --- | --- |
| **Bronze** | `bronze` (DuckDB tables) | `vendors`, `purchase_orders`, `goods_receipts`, `vendor_invoices`, `vendor_payments` | Raw CSV landing zone with `_ingested_at`, `_source_file`, and SHA-256 `_row_hash` for strict idempotency. |
| **Silver** | `silver` (dbt views) | `stg_vendors`, `stg_purchase_orders`, `stg_goods_receipts`, `stg_vendor_invoices`, `stg_vendor_payments` | Trimmed whitespace, normalized casing, explicit type casting, and `ROW_NUMBER()` deduplication. |
| **Gold** | `gold` (dbt tables) | `fct_three_way_match`, `fct_duplicate_invoices`, `fct_working_capital_kpis`, `dim_vendor_scorecard` | Analytics-ready business marts powering executive KPIs and root-cause audits. |

### Automated Data Quality & Testing
- **72 dbt data tests** (`dbt build` passes with **0 errors, 0 warnings**):
  - `unique`, `not_null`, `relationships`, and `accepted_values` across Bronze sources, Silver views, and Gold marts.
  - Custom singular SQL tests in `dbt_project/tests/`:
    - `assert_no_negative_payments.sql`
    - `assert_no_orphaned_gold_invoices.sql`
    - `assert_valid_three_way_match_at_risk.sql`
    - `assert_reasonable_dpo_bounds.sql`
- **dbt source freshness checks** (5/5 pass using `_ingested_at`).
- **`pytest` unit tests** verifying synthetic ERP schema/anomaly generation and Bronze ingestion idempotency (second run inserts `0` rows).

---

## Project Structure

```text
p2p-working-capital-pipeline/
├── .github/workflows/ci_pipeline.yml   # Push, PR & daily cron CI/CD workflow
├── app/dashboard.py                    # Executive Streamlit UI (gold schema only, Light/Dark theme)
├── dbt_project/
│   ├── dbt_project.yml
│   ├── profiles.yml
│   ├── macros/generate_schema_name.sql # Clean bronze/silver/gold schema names in DuckDB
│   ├── models/
│   │   ├── bronze/sources.yml
│   │   ├── silver/                     # 5 staging views + schema.yml
│   │   └── gold/                       # 4 business marts + schema.yml
│   └── tests/                          # 4 custom singular SQL integrity tests
├── src/
│   ├── config.py                       # Shared paths & constants
│   ├── generate_erp_data.py            # Seeded messy ERP generator + anomaly injector
│   └── ingest_bronze.py                # Idempotent DuckDB loader + structured logging
├── tests/
│   ├── test_generate_erp_data.py
│   └── test_ingest_bronze.py
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## Local Quickstart

```bash
# 1. Clone the repository
git clone https://github.com/jayavarman1/p2p-working-capital-pipeline.git
cd p2p-working-capital-pipeline

# 2. Create virtual environment & install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Generate synthetic ERP data & ingest into DuckDB Bronze layer
python -m src.generate_erp_data
python -m src.ingest_bronze

# 4. Build Medallion models & run all 72 dbt tests + source freshness
cd dbt_project
dbt build --profiles-dir .
dbt source freshness --profiles-dir .
cd ..

# 5. Run Python unit tests
pytest -v

# 6. Launch the Executive Streamlit Dashboard
streamlit run app/dashboard.py
```

---

## Dashboard Features
- **Light / Dark Theme Toggle** in the sidebar with matching Plotly templates.
- **Global Filters:** Vendor category, vendor name, and reporting month range.
- **Top KPI Row:** Total Spend, 3-Way Match Exception Value (\$), Potential Duplicate Exposure (\$), and Average DPO.
- **Three Executive Tabs:**
  1. **3-Way Match Exceptions:** Filter by variance type and minimum at-risk dollars; export flagged invoices as CSV.
  2. **Duplicate & Maverick Spend Audit:** Side-by-side root-cause drill-down tables and category exposure charts.
  3. **Working Capital & Vendor Scorecard:** Monthly DPO trend, Captured vs. Missed early-payment discounts chart, and sortable vendor reliability scorecard.

---

## Tech Stack
- **Python 3.11+** (modular, PEP 8 compliant)
- **DuckDB** (embedded analytical warehouse)
- **dbt-duckdb** (Medallion SQL transformations, freshness & automated tests)
- **Streamlit & Plotly** (executive BI dashboard)
- **pytest** (unit testing)
- **GitHub Actions** (CI/CD & daily scheduled pipeline run)
