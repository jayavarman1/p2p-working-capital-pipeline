"""Unit tests for idempotent Bronze ingestion into DuckDB."""

from pathlib import Path

import duckdb

from src.generate_erp_data import generate_erp_dataset
from src.ingest_bronze import ingest_all


def test_ingest_bronze_metadata_and_idempotency(tmp_path: Path) -> None:
    """Running Bronze ingestion twice should add metadata and avoid duplicate rows."""
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "warehouse" / "test_p2p.duckdb"

    generate_erp_dataset(
        output_dir=raw_dir,
        seed=7,
        num_vendors=15,
        num_pos=120,
    )

    first_run = ingest_all(raw_dir=raw_dir, duckdb_path=db_path, schema="bronze")
    assert len(first_run) == 5
    assert all(s.rows_inserted > 0 for s in first_run)

    # Confirm metadata columns exist and contain non-null audit values.
    with duckdb.connect(str(db_path), read_only=True) as conn:
        for stat in first_run:
            cols = {
                row[1]
                for row in conn.execute(f"PRAGMA table_info('{stat.table}')").fetchall()
            }
            assert {"_ingested_at", "_source_file", "_row_hash"}.issubset(cols)
            null_hashes = conn.execute(
                f"SELECT COUNT(*) FROM {stat.table} WHERE _row_hash IS NULL"
            ).fetchone()[0]
            assert null_hashes == 0
        counts_after_first = {
            stat.table: conn.execute(f"SELECT COUNT(*) FROM {stat.table}").fetchone()[0]
            for stat in first_run
        }

    # Re-run ingestion: zero new rows should be inserted.
    second_run = ingest_all(raw_dir=raw_dir, duckdb_path=db_path, schema="bronze")
    assert all(s.rows_inserted == 0 for s in second_run)

    with duckdb.connect(str(db_path), read_only=True) as conn:
        counts_after_second = {
            stat.table: conn.execute(f"SELECT COUNT(*) FROM {stat.table}").fetchone()[0]
            for stat in second_run
        }

    assert counts_after_first == counts_after_second
