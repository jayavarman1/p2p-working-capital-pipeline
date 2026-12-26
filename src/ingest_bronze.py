"""Idempotent Bronze layer ingestion from raw CSV files into DuckDB.

Loads each ERP CSV file from ``data/raw/`` into the ``bronze`` schema of
``warehouse/p2p_analytics.duckdb``, attaching ingestion audit metadata:
- ``_ingested_at``: UTC timestamp when the batch ran
- ``_source_file``: basename of the source CSV file
- ``_row_hash``: deterministic SHA-256 hash of business columns for idempotency
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from src.config import BRONZE_SCHEMA, DATA_RAW_DIR, DUCKDB_PATH, RAW_TABLES

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestionStats:
    """Per-table ingestion metrics returned for logging and verification."""

    table: str
    source_file: str
    rows_read: int
    rows_inserted: int
    rows_skipped: int
    elapsed_seconds: float


def compute_row_hash(row: pd.Series) -> str:
    """Compute a deterministic SHA-256 hex digest across business columns."""
    canonical = "||".join("" if pd.isna(val) else str(val) for val in row.values)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def add_bronze_metadata(df: pd.DataFrame, source_file: str) -> pd.DataFrame:
    """Attach ``_ingested_at``, ``_source_file``, and ``_row_hash`` columns."""
    enriched = df.copy()
    ingested_at = datetime.now(timezone.utc).replace(tzinfo=None)
    row_hashes = enriched.apply(compute_row_hash, axis=1)
    enriched["_ingested_at"] = ingested_at
    enriched["_source_file"] = source_file
    enriched["_row_hash"] = row_hashes
    return enriched


def ingest_table(
    conn: duckdb.DuckDBPyConnection,
    table_name: str,
    csv_path: Path,
    schema: str = BRONZE_SCHEMA,
) -> IngestionStats:
    """Idempotently ingest a single CSV file into a DuckDB Bronze table."""
    start = time.perf_counter()
    if not csv_path.exists():
        raise FileNotFoundError(f"Expected raw file not found: {csv_path}")

    raw_df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    rows_read = len(raw_df)

    # Replace empty strings with None so SQL NULL semantics are preserved cleanly.
    raw_df = raw_df.replace({"": None})
    enriched_df = add_bronze_metadata(raw_df, source_file=csv_path.name)

    # Deduplicate exact duplicate hashes inside the incoming batch while keeping first seen.
    deduped_batch = enriched_df.drop_duplicates(subset=["_row_hash"], keep="first").copy()
    fq_table = f"{schema}.{table_name}"

    conn.register("_incoming_batch", deduped_batch)
    try:
        table_exists = (
            conn.execute(
                """
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema = ? AND table_name = ?
                """,
                [schema, table_name],
            ).fetchone()[0]
            > 0
        )

        if not table_exists:
            conn.execute(f"CREATE TABLE {fq_table} AS SELECT * FROM _incoming_batch")
            rows_inserted = len(deduped_batch)
        else:
            existing_before = conn.execute(f"SELECT COUNT(*) FROM {fq_table}").fetchone()[0]
            conn.execute(
                f"""
                INSERT INTO {fq_table}
                SELECT b.*
                FROM _incoming_batch AS b
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM {fq_table} AS t
                    WHERE t._row_hash = b._row_hash
                )
                """
            )
            existing_after = conn.execute(f"SELECT COUNT(*) FROM {fq_table}").fetchone()[0]
            rows_inserted = existing_after - existing_before
    finally:
        conn.unregister("_incoming_batch")

    elapsed = round(time.perf_counter() - start, 3)
    rows_skipped = rows_read - rows_inserted
    stats = IngestionStats(
        table=fq_table,
        source_file=csv_path.name,
        rows_read=rows_read,
        rows_inserted=rows_inserted,
        rows_skipped=rows_skipped,
        elapsed_seconds=elapsed,
    )
    logger.info(
        "Ingested table=%s file=%s read=%d inserted=%d skipped=%d elapsed=%.3fs",
        stats.table,
        stats.source_file,
        stats.rows_read,
        stats.rows_inserted,
        stats.rows_skipped,
        stats.elapsed_seconds,
    )
    return stats


def ingest_all(
    raw_dir: Path = DATA_RAW_DIR,
    duckdb_path: Path = DUCKDB_PATH,
    schema: str = BRONZE_SCHEMA,
) -> list[IngestionStats]:
    """Ingest all raw ERP CSV files into the DuckDB Bronze schema."""
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Connecting to DuckDB warehouse at %s", duckdb_path)

    all_stats: list[IngestionStats] = []
    with duckdb.connect(str(duckdb_path)) as conn:
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        for table_name, filename in RAW_TABLES.items():
            stats = ingest_table(
                conn=conn,
                table_name=table_name,
                csv_path=raw_dir / filename,
                schema=schema,
            )
            all_stats.append(stats)

    total_inserted = sum(s.rows_inserted for s in all_stats)
    total_skipped = sum(s.rows_skipped for s in all_stats)
    logger.info(
        "Bronze ingestion finished: tables=%d total_inserted=%d total_skipped=%d",
        len(all_stats),
        total_inserted,
        total_skipped,
    )
    return all_stats


def main() -> None:
    """CLI entrypoint for idempotent Bronze ingestion."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    ingest_all()


if __name__ == "__main__":
    main()
