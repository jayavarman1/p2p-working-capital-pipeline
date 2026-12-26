"""Unit tests for synthetic ERP data generation and anomaly injection."""

from pathlib import Path

import pandas as pd

from src.generate_erp_data import generate_erp_dataset


def test_generate_erp_dataset_schemas_and_anomalies(tmp_path: Path) -> None:
    """Generated ERP CSVs should match required schemas, volumes, and anomalies."""
    summary = generate_erp_dataset(
        output_dir=tmp_path,
        seed=42,
        num_vendors=50,
        num_pos=600,
    )

    assert summary.vendors == 50
    assert summary.purchase_orders >= 600
    assert summary.goods_receipts > 500
    assert summary.vendor_invoices > 550
    assert summary.vendor_payments > 450

    # Verify all required anomalies were injected.
    assert summary.qty_variance_invoices > 0
    assert summary.price_variance_invoices > 0
    assert summary.combined_variance_invoices > 0
    assert summary.duplicate_invoices > 0
    assert summary.maverick_invoices > 0
    assert summary.missed_discount_payments > 0

    expected_schemas = {
        "vendors.csv": {
            "vendor_id",
            "name",
            "category",
            "payment_terms_days",
            "early_pay_discount_pct",
            "country",
        },
        "purchase_orders.csv": {
            "po_id",
            "vendor_id",
            "item_id",
            "order_date",
            "ordered_qty",
            "unit_price",
            "status",
        },
        "goods_receipts.csv": {
            "gr_id",
            "po_id",
            "receipt_date",
            "received_qty",
            "warehouse_id",
        },
        "vendor_invoices.csv": {
            "invoice_id",
            "po_id",
            "vendor_id",
            "invoice_date",
            "due_date",
            "billed_qty",
            "billed_unit_price",
            "total_amount",
        },
        "vendor_payments.csv": {
            "payment_id",
            "invoice_id",
            "payment_date",
            "paid_amount",
            "payment_method",
        },
    }

    for filename, cols in expected_schemas.items():
        path = tmp_path / filename
        assert path.exists(), f"Missing generated file: {filename}"
        df = pd.read_csv(path)
        assert cols.issubset(df.columns), f"Schema mismatch in {filename}: {df.columns}"
        assert len(df) > 0

    # Confirm maverick spend rows have NULL po_id.
    inv_df = pd.read_csv(tmp_path / "vendor_invoices.csv")
    assert inv_df["po_id"].isna().sum() >= summary.maverick_invoices
