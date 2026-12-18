"""Modify the Delta table and measure operation times."""

import argparse
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import duckdb
from deltalake import DeltaTable, write_deltalake
from deltalake.exceptions import DeltaError
from deltalake.schema import Field, PrimitiveType

from results import save_result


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

    save_result(
        "add-column", version_before, updated.version(),
        rows_before, updated.count(), columns_before, len(updated.schema().fields),
        duration_ms=elapsed_ms,
    )
    print("Added nullable string column: note")
    print(f"Operation time: {elapsed_ms:.3f} ms")
    print(f"Version: {version_before} -> {updated.version()}")
    print(f"Columns: {columns_before} -> {len(updated.schema().fields)}")
    print(f"Rows: {rows_before:,} -> {updated.count():,}")
    print("Validation passed: row count and Parquet file contents are unchanged.")
    print("Result saved to results.csv.")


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

    save_result(
        "drop-column", version_before, updated.version(),
        rows_before, updated.count(), len(columns_before), len(updated.schema().fields),
        duration_ms=elapsed_ms,
    )
    print("Removed column: note (data rewritten without this column)")
    print(f"Operation time: {elapsed_ms:.3f} ms")
    print(f"Version: {version_before} -> {updated.version()}")
    print(f"Columns: {len(columns_before)} -> {len(updated.schema().fields)}")
    print(f"Rows: {rows_before:,} -> {updated.count():,}")
    print("Validation passed: row count is unchanged; historical Parquet files are intact.")
    print("Result saved to results.csv.")


def add_rows() -> None:
    if not (DELTA_PATH / "_delta_log").is_dir():
        raise FileNotFoundError("Delta table not found. Run ingest.py first.")

    table = DeltaTable(DELTA_PATH)
    version_before = table.version()
    rows_before = table.count()
    schema_before = table.schema().to_json()
    files_before = parquet_hashes(table)
    rows_to_add = 10

    with duckdb.connect() as connection:
        connection.execute("INSTALL delta")
        connection.execute("LOAD delta")
        connection.table_function("delta_scan", [DELTA_PATH.as_posix()]).create_view("taxi")
        demo_count = connection.execute(
            "SELECT count(*) FROM taxi WHERE vendorid = -1"
        ).fetchall()[0][0]
        if demo_count:
            print("Demo rows (vendorid = -1) already exist. Operation skipped; no new version created.")
            return

        # Prepare ten rows in memory before measuring the append operation.
        connection.execute("""
            CREATE TEMP TABLE new_trips AS
            SELECT * REPLACE (-1::BIGINT AS vendorid)
            FROM taxi
            ORDER BY tpep_pickup_datetime, tpep_dropoff_datetime,
                     passenger_count, trip_distance, total_amount
            LIMIT 10
        """)
        if connection.execute("SELECT count(*) FROM new_trips").fetchall()[0][0] != rows_to_add:
            raise ValueError("Not enough source rows to prepare ten demo trips.")
        data = connection.table("new_trips")

        start = perf_counter()
        write_deltalake(DELTA_PATH, data, mode="append")
        elapsed_ms = (perf_counter() - start) * 1000

    updated = DeltaTable(DELTA_PATH)
    if updated.count() != rows_before + rows_to_add:
        raise ValueError("Unexpected row count after adding demo trips.")
    if updated.schema().to_json() != schema_before:
        raise ValueError("Schema changed after adding demo trips.")
    files_after = parquet_hashes(updated)
    if any(files_after.get(path) != digest for path, digest in files_before.items()):
        raise ValueError("Existing Parquet files changed after adding demo trips.")

    save_result(
        "add-rows", version_before, updated.version(),
        rows_before, updated.count(), len(table.schema().fields), len(updated.schema().fields),
        duration_ms=elapsed_ms,
    )
    print(f"Added demo trips: {rows_to_add} (marked with vendorid = -1)")
    print(f"Operation time: {elapsed_ms:.3f} ms")
    print(f"Version: {version_before} -> {updated.version()}")
    print(f"Rows: {rows_before:,} -> {updated.count():,}")
    print(f"Columns: {len(updated.schema().fields)} (unchanged)")
    print("Validation passed: schema and existing Parquet files are unchanged.")
    print("Result saved to results.csv.")


def delete_rows() -> None:
    if not (DELTA_PATH / "_delta_log").is_dir():
        raise FileNotFoundError("Delta table not found. Run ingest.py first.")

    table = DeltaTable(DELTA_PATH)
    version_before = table.version()
    rows_before = table.count()
    schema_before = table.schema().to_json()
    files_before = parquet_hashes(table)

    with duckdb.connect() as connection:
        connection.execute("INSTALL delta")
        connection.execute("LOAD delta")
        demo_count = connection.execute(
            "SELECT count(*) FROM delta_scan(?) WHERE vendorid = -1",
            [DELTA_PATH.as_posix()],
        ).fetchall()[0][0]
        if not demo_count:
            print("No demo rows (vendorid = -1) found. Operation skipped; no new version created.")
            return

        start = perf_counter()
        table.delete("vendorid = -1")
        elapsed_ms = (perf_counter() - start) * 1000

        remaining_demo_rows = connection.execute(
            "SELECT count(*) FROM delta_scan(?) WHERE vendorid = -1",
            [DELTA_PATH.as_posix()],
        ).fetchall()[0][0]

    updated = DeltaTable(DELTA_PATH)
    if updated.count() != rows_before - demo_count:
        raise ValueError("Unexpected row count after deleting demo trips.")
    if remaining_demo_rows:
        raise ValueError("Some demo trips remain after deletion.")
    if updated.schema().to_json() != schema_before:
        raise ValueError("Schema changed after deleting demo trips.")
    previous = DeltaTable(DELTA_PATH, version=version_before)
    if parquet_hashes(previous) != files_before:
        raise ValueError("Historical Parquet files changed after deleting demo trips.")

    save_result(
        "delete-rows", version_before, updated.version(),
        rows_before, updated.count(), len(previous.schema().fields), len(updated.schema().fields),
        duration_ms=elapsed_ms,
    )
    print(f"Deleted demo trips: {demo_count} (vendorid = -1)")
    print(f"Operation time: {elapsed_ms:.3f} ms")
    print(f"Version: {version_before} -> {updated.version()}")
    print(f"Rows: {rows_before:,} -> {updated.count():,}")
    print(f"Columns: {len(updated.schema().fields)} (unchanged)")
    print("Validation passed: no demo rows remain; schema and historical Parquet files are intact.")
    print("Result saved to results.csv.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation",
        choices=["add-column", "drop-column", "add-rows", "delete-rows"],
        nargs="?",
        default="add-column",
        help="Operation to perform (default: add-column).",
    )
    args = parser.parse_args()
    try:
        if args.operation == "add-column":
            add_column()
        elif args.operation == "drop-column":
            drop_column()
        elif args.operation == "add-rows":
            add_rows()
        else:
            delete_rows()
    except (OSError, ValueError, duckdb.Error, DeltaError) as error:
        print(f"Transformation failed: {error}", file=sys.stderr)
        sys.exit(1)
