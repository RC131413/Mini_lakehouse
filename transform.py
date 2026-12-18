"""Add a column to the Delta table and measure the operation time."""

import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from deltalake import DeltaTable
from deltalake.exceptions import DeltaError
from deltalake.schema import Field, PrimitiveType


DELTA_PATH = Path(__file__).resolve().parent / "data" / "delta" / "yellow_taxi"


def parquet_hashes(table: DeltaTable) -> dict[str, str]:
    """Record file contents so we can detect changes to existing Parquet data."""
    return {
        path: sha256(Path(path).read_bytes()).hexdigest()
        for path in table.file_uris()
    }


def add_column() -> None:
    if not (DELTA_PATH / "_delta_log").is_dir():
        raise FileNotFoundError("Delta table not found. Run ingest.py first.")

    table = DeltaTable(DELTA_PATH)
    if "note" in [field.name for field in table.schema().fields]:
        print("Column 'note' already exists. Operation skipped; no new version created.")
        return

    version_before = table.version()
    rows_before = table.count()
    columns_before = len(table.schema().fields)
    files_before = parquet_hashes(table)
    new_column = Field("note", PrimitiveType("string"), nullable=True)

    start = perf_counter()
    table.alter.add_columns(new_column)
    elapsed_ms = (perf_counter() - start) * 1000

    updated = DeltaTable(DELTA_PATH)
    if updated.count() != rows_before:
        raise ValueError("Row count changed after adding the column.")
    if parquet_hashes(updated) != files_before:
        raise ValueError("Parquet files changed after adding the column.")
    if len(updated.schema().fields) != columns_before + 1:
        raise ValueError("Unexpected column count after adding the column.")

    print("Added nullable string column: note")
    print(f"Operation time: {elapsed_ms:.3f} ms")
    print(f"Version: {version_before} -> {updated.version()}")
    print(f"Columns: {columns_before} -> {len(updated.schema().fields)}")
    print(f"Rows: {rows_before:,} -> {updated.count():,}")
    print("Validation passed: row count and Parquet file contents are unchanged.")


if __name__ == "__main__":
    try:
        add_column()
    except (OSError, ValueError, DeltaError) as error:
        print(f"Transformation failed: {error}", file=sys.stderr)
        sys.exit(1)
