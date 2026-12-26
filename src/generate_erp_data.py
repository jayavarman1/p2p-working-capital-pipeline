"""Synthetic ERP data generator for the Procure-to-Pay (P2P) pipeline.

Generates 12 months of realistic, messy relational ERP data across 50 vendors
and 5,000+ purchase orders into ``data/raw/``, intentionally injecting:
- 3-way match failures (quantity variance and >2% price variance)
- Duplicate vendor invoices (same vendor, same amount, within 3 days)
- Maverick spend (invoices with NULL ``po_id``)
- Missed early-payment discounts (paid after net-10 discount window)
- Raw data hygiene issues (mixed casing, whitespace, exact duplicate rows)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import (
    DATA_RAW_DIR,
    DEFAULT_NUM_POS,
    DEFAULT_NUM_VENDORS,
    DEFAULT_SEED,
    EARLY_PAY_DISCOUNT_WINDOW_DAYS,
)

logger = logging.getLogger(__name__)

VENDOR_PREFIXES = [
    "Apex",
    "Meridian",
    "Northstar",
    "Summit",
    "Ironclad",
    "Vanguard",
    "Atlas",
    "Pacific",
    "BlueLine",
    "Sterling",
    "Cobalt",
    "Horizon",
    "Crestview",
    "Solstice",
    "Kestrel",
    "Harbor",
    "Granite",
    "Quantum",
    "Redwood",
    "Bridgeport",
    "Catalyst",
    "Pinnacle",
    "Evergreen",
    "Veridian",
    "Vector",
]

VENDOR_SUFFIXES = [
    "Industrial",
    "Logistics",
    "Supply Co",
    "Systems",
    "Materials",
    "Solutions",
    "Global",
    "Partners",
    "Corp",
    "Holdings",
]

CATEGORIES = [
    "Raw Materials",
    "Logistics",
    "IT & Cloud",
    "Packaging",
    "Facilities",
    "Professional Services",
]

COUNTRIES = ["USA", "Germany", "India", "UK", "Canada", "Mexico", "Netherlands", "Japan"]
WAREHOUSES = ["WH-EAST-01", "WH-WEST-02", "WH-CENT-03", "WH-EU-04"]
PAYMENT_METHODS = ["ACH", "wire", "check", "virtual_card"]
PAYMENT_TERMS = [15, 30, 45, 60]
DISCOUNT_OPTIONS = [0.0, 0.0, 0.01, 0.02, 0.03]

CATEGORY_PRICE_RANGES: dict[str, tuple[float, float]] = {
    "Raw Materials": (18.0, 240.0),
    "Logistics": (45.0, 380.0),
    "IT & Cloud": (120.0, 1200.0),
    "Packaging": (4.0, 42.0),
    "Facilities": (25.0, 260.0),
    "Professional Services": (150.0, 950.0),
}


@dataclass(frozen=True)
class GenerationSummary:
    """Counts of generated ERP records and injected anomalies."""

    vendors: int
    purchase_orders: int
    goods_receipts: int
    vendor_invoices: int
    vendor_payments: int
    qty_variance_invoices: int
    price_variance_invoices: int
    combined_variance_invoices: int
    duplicate_invoices: int
    maverick_invoices: int
    missed_discount_payments: int


def _messy_text(rng: np.random.Generator, value: str, prob: float = 0.06) -> str:
    """Randomly inject light casing or whitespace issues for Silver layer cleanup."""
    roll = rng.random()
    if roll < prob / 3:
        return f"  {value} "
    if roll < 2 * prob / 3:
        return value.upper()
    if roll < prob:
        return value.lower()
    return value


def generate_vendors(
    rng: np.random.Generator,
    num_vendors: int = DEFAULT_NUM_VENDORS,
) -> pd.DataFrame:
    """Generate master vendor data with payment terms and early-pay discounts."""
    used_names: set[str] = set()
    rows: list[dict[str, object]] = []
    for i in range(1, num_vendors + 1):
        while True:
            name = f"{rng.choice(VENDOR_PREFIXES)} {rng.choice(VENDOR_SUFFIXES)}"
            if name not in used_names:
                used_names.add(name)
                break
        category = str(rng.choice(CATEGORIES))
        terms = int(rng.choice(PAYMENT_TERMS, p=[0.15, 0.45, 0.25, 0.15]))
        discount = float(rng.choice(DISCOUNT_OPTIONS, p=[0.35, 0.10, 0.20, 0.25, 0.10]))
        rows.append(
            {
                "vendor_id": f"VND-{i:04d}",
                "name": name,
                "category": _messy_text(rng, category, prob=0.08),
                "payment_terms_days": terms,
                "early_pay_discount_pct": discount,
                "country": str(rng.choice(COUNTRIES, p=[0.40, 0.14, 0.12, 0.10, 0.08, 0.06, 0.05, 0.05])),
            }
        )
    return pd.DataFrame(rows)


def generate_erp_dataset(
    output_dir: Path = DATA_RAW_DIR,
    seed: int = DEFAULT_SEED,
    num_vendors: int = DEFAULT_NUM_VENDORS,
    num_pos: int = DEFAULT_NUM_POS,
    end_date: date | None = None,
) -> GenerationSummary:
    """Generate full relational P2P dataset with realistic anomalies and save CSVs."""
    rng = np.random.default_rng(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    ref_end_date = end_date or date.today()
    start_date = ref_end_date - timedelta(days=364)

    vendors_df = generate_vendors(rng, num_vendors=num_vendors)
    vendor_lookup = {
        row["vendor_id"]: {
            "category": str(row["category"]).strip().title(),
            "payment_terms_days": int(row["payment_terms_days"]),
            "early_pay_discount_pct": float(row["early_pay_discount_pct"]),
        }
        for _, row in vendors_df.iterrows()
    }
    vendor_ids = list(vendor_lookup.keys())

    # Assign a few vendors higher billing/delivery risk profiles for realistic scorecards.
    risky_vendors = set(rng.choice(vendor_ids, size=min(8, num_vendors), replace=False))
    item_pool = {
        cat: [f"ITM-{cat[:3].upper()}-{idx:03d}" for idx in range(1, 21)]
        for cat in CATEGORIES
    }

    po_rows: list[dict[str, object]] = []
    gr_rows: list[dict[str, object]] = []
    inv_rows: list[dict[str, object]] = []
    pay_rows: list[dict[str, object]] = []

    gr_seq = 1
    inv_seq = 1
    pay_seq = 1

    qty_var_count = 0
    price_var_count = 0
    combo_var_count = 0
    dup_count = 0
    maverick_count = 0
    missed_discount_count = 0

    for po_idx in range(1, num_pos + 1):
        po_id = f"PO-{po_idx:06d}"
        vendor_id = str(rng.choice(vendor_ids))
        v_meta = vendor_lookup[vendor_id]
        category = v_meta["category"]
        # Normalize category key after _messy_text formatting
        cat_key = next((c for c in CATEGORIES if c.lower() == category.lower()), "Raw Materials")
        item_id = str(rng.choice(item_pool[cat_key]))

        low_price, high_price = CATEGORY_PRICE_RANGES[cat_key]
        unit_price = round(float(rng.uniform(low_price, high_price)), 2)
        ordered_qty = int(rng.integers(5, 180))
        order_date = start_date + timedelta(days=int(rng.integers(0, 350)))

        # Status distribution
        status_roll = rng.random()
        if status_roll < 0.03:
            status = "cancelled"
        elif status_roll < 0.08:
            status = "partially_received"
        elif status_roll < 0.45:
            status = "received"
        else:
            status = "closed"

        po_rows.append(
            {
                "po_id": po_id,
                "vendor_id": vendor_id,
                "item_id": item_id,
                "order_date": order_date.isoformat(),
                "ordered_qty": ordered_qty,
                "unit_price": unit_price,
                "status": _messy_text(rng, status, prob=0.06),
            }
        )

        if status == "cancelled":
            continue

        # Goods Receipt(s)
        is_risky = vendor_id in risky_vendors
        if status == "partially_received":
            received_qty = max(1, int(ordered_qty * rng.uniform(0.55, 0.90)))
        elif is_risky and rng.random() < 0.25:
            received_qty = max(1, int(ordered_qty * rng.uniform(0.78, 0.96)))
        else:
            received_qty = ordered_qty

        receipt_date = order_date + timedelta(days=int(rng.integers(2, 16)))
        receipt_date = min(receipt_date, ref_end_date)

        gr_rows.append(
            {
                "gr_id": f"GR-{gr_seq:06d}",
                "po_id": po_id,
                "receipt_date": receipt_date.isoformat(),
                "received_qty": received_qty,
                "warehouse_id": str(rng.choice(WAREHOUSES)),
            }
        )
        gr_seq += 1

        # Vendor Invoice linked to PO
        inv_date = receipt_date + timedelta(days=int(rng.integers(1, 8)))
        inv_date = min(inv_date, ref_end_date)
        due_date = inv_date + timedelta(days=v_meta["payment_terms_days"])

        billed_qty = received_qty
        billed_unit_price = unit_price

        anomaly_roll = rng.random()
        qty_fail_thresh = 0.14 if is_risky else 0.035
        price_fail_thresh = qty_fail_thresh + (0.11 if is_risky else 0.03)
        combo_fail_thresh = price_fail_thresh + (0.04 if is_risky else 0.01)

        if anomaly_roll < qty_fail_thresh:
            # Quantity variance: billed more than received
            extra_qty = max(1, int(np.ceil(received_qty * rng.uniform(0.06, 0.25))))
            billed_qty = received_qty + extra_qty
            qty_var_count += 1
        elif anomaly_roll < price_fail_thresh:
            # Price variance strictly > 2%
            billed_unit_price = round(unit_price * float(rng.uniform(1.035, 1.18)), 2)
            price_var_count += 1
        elif anomaly_roll < combo_fail_thresh:
            extra_qty = max(1, int(np.ceil(received_qty * rng.uniform(0.05, 0.20))))
            billed_qty = received_qty + extra_qty
            billed_unit_price = round(unit_price * float(rng.uniform(1.035, 1.14)), 2)
            combo_var_count += 1

        total_amount = round(billed_qty * billed_unit_price, 2)
        invoice_id = f"INV-{inv_seq:06d}"
        inv_seq += 1

        inv_record = {
            "invoice_id": invoice_id,
            "po_id": po_id,
            "vendor_id": vendor_id,
            "invoice_date": inv_date.isoformat(),
            "due_date": due_date.isoformat(),
            "billed_qty": billed_qty,
            "billed_unit_price": billed_unit_price,
            "total_amount": total_amount,
        }
        inv_rows.append(inv_record)

        # Duplicate invoice injection (~2.5%)
        if rng.random() < 0.025:
            dup_date = min(inv_date + timedelta(days=int(rng.integers(0, 4))), ref_end_date)
            dup_due = dup_date + timedelta(days=v_meta["payment_terms_days"])
            inv_rows.append(
                {
                    "invoice_id": f"INV-{inv_seq:06d}",
                    "po_id": po_id,
                    "vendor_id": vendor_id,
                    "invoice_date": dup_date.isoformat(),
                    "due_date": dup_due.isoformat(),
                    "billed_qty": billed_qty,
                    "billed_unit_price": billed_unit_price,
                    "total_amount": total_amount,
                }
            )
            inv_seq += 1
            dup_count += 1

        # Vendor Payment (~92% paid, ~8% still open)
        if rng.random() < 0.92:
            disc_pct = v_meta["early_pay_discount_pct"]
            terms_days = v_meta["payment_terms_days"]
            if disc_pct > 0:
                if rng.random() < 0.30:
                    # Captured early-pay discount within 10-day window
                    days_to_pay = int(rng.integers(3, EARLY_PAY_DISCOUNT_WINDOW_DAYS + 1))
                    paid_amount = round(total_amount * (1.0 - disc_pct), 2)
                else:
                    # Missed early-pay discount: paid after day 10
                    days_to_pay = int(rng.integers(EARLY_PAY_DISCOUNT_WINDOW_DAYS + 3, terms_days + 22))
                    paid_amount = total_amount
                    missed_discount_count += 1
            else:
                days_to_pay = int(rng.integers(max(5, terms_days - 12), terms_days + 18))
                paid_amount = total_amount

            pay_date = inv_date + timedelta(days=days_to_pay)
            pay_rows.append(
                {
                    "payment_id": f"PAY-{pay_seq:06d}",
                    "invoice_id": invoice_id,
                    "payment_date": pay_date.isoformat(),
                    "paid_amount": paid_amount,
                    "payment_method": _messy_text(rng, str(rng.choice(PAYMENT_METHODS)), prob=0.07),
                }
            )
            pay_seq += 1

    # Inject Maverick Spend invoices (no PO, ~3% of PO count)
    num_maverick = max(15, int(num_pos * 0.03))
    for _ in range(num_maverick):
        vendor_id = str(rng.choice(vendor_ids))
        v_meta = vendor_lookup[vendor_id]
        inv_date = start_date + timedelta(days=int(rng.integers(0, 355)))
        due_date = inv_date + timedelta(days=v_meta["payment_terms_days"])
        billed_qty = int(rng.integers(1, 25))
        billed_unit_price = round(float(rng.uniform(75.0, 650.0)), 2)
        total_amount = round(billed_qty * billed_unit_price, 2)
        invoice_id = f"INV-{inv_seq:06d}"
        inv_seq += 1
        maverick_count += 1

        inv_rows.append(
            {
                "invoice_id": invoice_id,
                "po_id": None,
                "vendor_id": vendor_id,
                "invoice_date": inv_date.isoformat(),
                "due_date": due_date.isoformat(),
                "billed_qty": billed_qty,
                "billed_unit_price": billed_unit_price,
                "total_amount": total_amount,
            }
        )

        # Pay most maverick invoices as well
        if rng.random() < 0.88:
            pay_date = inv_date + timedelta(days=int(rng.integers(12, v_meta["payment_terms_days"] + 15)))
            pay_rows.append(
                {
                    "payment_id": f"PAY-{pay_seq:06d}",
                    "invoice_id": invoice_id,
                    "payment_date": pay_date.isoformat(),
                    "paid_amount": total_amount,
                    "payment_method": _messy_text(rng, str(rng.choice(PAYMENT_METHODS)), prob=0.05),
                }
            )
            pay_seq += 1

    po_df = pd.DataFrame(po_rows)
    gr_df = pd.DataFrame(gr_rows)
    inv_df = pd.DataFrame(inv_rows)
    pay_df = pd.DataFrame(pay_rows)

    # Inject a handful of exact raw duplicate rows to test Silver deduplication.
    if len(po_df) >= 5:
        po_df = pd.concat([po_df, po_df.iloc[:5]], ignore_index=True)
    if len(inv_df) >= 5:
        inv_df = pd.concat([inv_df, inv_df.iloc[:5]], ignore_index=True)

    vendors_df.to_csv(output_dir / "vendors.csv", index=False)
    po_df.to_csv(output_dir / "purchase_orders.csv", index=False)
    gr_df.to_csv(output_dir / "goods_receipts.csv", index=False)
    inv_df.to_csv(output_dir / "vendor_invoices.csv", index=False)
    pay_df.to_csv(output_dir / "vendor_payments.csv", index=False)

    summary = GenerationSummary(
        vendors=len(vendors_df),
        purchase_orders=len(po_df),
        goods_receipts=len(gr_df),
        vendor_invoices=len(inv_df),
        vendor_payments=len(pay_df),
        qty_variance_invoices=qty_var_count,
        price_variance_invoices=price_var_count,
        combined_variance_invoices=combo_var_count,
        duplicate_invoices=dup_count,
        maverick_invoices=maverick_count,
        missed_discount_payments=missed_discount_count,
    )
    logger.info("ERP dataset generation complete: %s", summary)
    return summary


def main() -> None:
    """CLI entrypoint for generating synthetic ERP CSV files."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    generate_erp_dataset()


if __name__ == "__main__":
    main()
