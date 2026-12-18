"""Add or remove a Delta table column and measure the operation time."""

import argparse
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import duckdb
from deltalake import DeltaTable, write_deltalake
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


def drop_column() -> None:
    if not (DELTA_PATH / "_delta_log").is_dir():
        raise FileNotFoundError("Delta table not found. Run ingest.py first.")

    table = DeltaTable(DELTA_PATH)
    columns_before = [field.name for field in table.schema().fields]
    if "note" not in columns_before:
        print("Column 'note' does not exist. Operation skipped; no new version created.")
        return

    version_before = table.version()
    rows_before = table.count()
    files_before = parquet_hashes(table)

    with duckdb.connect() as connection:
        connection.execute("INSTALL delta")
        connection.execute("LOAD delta")
        data = connection.table_function(
            "delta_scan", [DELTA_PATH.as_posix()]
        ).project("* EXCLUDE (note)")

        start = perf_counter()
        write_deltalake(DELTA_PATH, data, mode="overwrite", schema_mode="overwrite")
        elapsed_ms = (perf_counter() - start) * 1000

    updated = DeltaTable(DELTA_PATH)
    if updated.count() != rows_before:
        raise ValueError("Row count changed after removing the column.")
    expected_columns = [name for name in columns_before if name != "note"]
    if [field.name for field in updated.schema().fields] != expected_columns:
        raise ValueError("Unexpected columns after removing 'note'.")
    previous = DeltaTable(DELTA_PATH, version=version_before)
    if parquet_hashes(previous) != files_before:
        raise ValueError("Historical Parquet files changed after removing the column.")

    print("Removed column: note (data rewritten without this column)")
    print(f"Operation time: {elapsed_ms:.3f} ms")
    print(f"Version: {version_before} -> {updated.version()}")
    print(f"Columns: {len(columns_before)} -> {len(updated.schema().fields)}")
    print(f"Rows: {rows_before:,} -> {updated.count():,}")
    print("Validation passed: row count is unchanged; historical Parquet files are intact.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation",
        choices=["add-column", "drop-column"],
        nargs="?",
        default="add-column",
        help="Operation to perform (default: add-column).",
    )
    args = parser.parse_args()
    try:
        if args.operation == "add-column":
            add_column()
        else:
            drop_column()
    except (OSError, ValueError, duckdb.Error, DeltaError) as error:
        print(f"Transformation failed: {error}", file=sys.stderr)
        sys.exit(1)
