"""Shared configuration paths and constants for the P2P pipeline."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = PROJECT_ROOT / "data" / "raw"
WAREHOUSE_DIR = PROJECT_ROOT / "warehouse"
DUCKDB_PATH = WAREHOUSE_DIR / "p2p_analytics.duckdb"
BRONZE_SCHEMA = "bronze"

RAW_TABLES: dict[str, str] = {
    "vendors": "vendors.csv",
    "purchase_orders": "purchase_orders.csv",
    "goods_receipts": "goods_receipts.csv",
    "vendor_invoices": "vendor_invoices.csv",
    "vendor_payments": "vendor_payments.csv",
}

DEFAULT_SEED = 42
DEFAULT_NUM_VENDORS = 50
DEFAULT_NUM_POS = 5200
EARLY_PAY_DISCOUNT_WINDOW_DAYS = 10
