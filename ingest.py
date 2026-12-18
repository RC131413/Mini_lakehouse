"""Import the local taxi CSV into a new Delta Lake table."""

import csv
import sys

import duckdb
from deltalake import DeltaTable, write_deltalake
from deltalake.exceptions import DeltaError

from download_dataset import OUTPUT_PATH, validate_csv
from results import reset_results


DELTA_PATH = OUTPUT_PATH.parent.parent / "delta" / "yellow_taxi"
COLUMN_TYPES = {
    "vendorid": "BIGINT",
    "tpep_pickup_datetime": "TIMESTAMP",
    "tpep_dropoff_datetime": "TIMESTAMP",
    "passenger_count": "BIGINT",
    "trip_distance": "DOUBLE",
    "pickup_longitude": "DOUBLE",
    "pickup_latitude": "DOUBLE",
    "ratecodeid": "BIGINT",
    "store_and_fwd_flag": "VARCHAR",
    "dropoff_longitude": "DOUBLE",
    "dropoff_latitude": "DOUBLE",
    "payment_type": "BIGINT",
    "fare_amount": "DECIMAL(12,2)",
    "extra": "DECIMAL(12,2)",
    "mta_tax": "DECIMAL(12,2)",
    "tip_amount": "DECIMAL(12,2)",
    "tolls_amount": "DECIMAL(12,2)",
    "improvement_surcharge": "DECIMAL(12,2)",
    "total_amount": "DECIMAL(12,2)",
    "pulocationid": "VARCHAR",
    "dolocationid": "VARCHAR",
}


def ingest() -> None:
    if DELTA_PATH.exists():
        raise FileExistsError(f"{DELTA_PATH} already exists. Import will not overwrite it.")
    if not OUTPUT_PATH.is_file():
        raise FileNotFoundError("CSV not found. Run download_dataset.py first.")

    row_count = validate_csv(OUTPUT_PATH)
    print(f"Importing {row_count:,} rows into Delta Lake...", flush=True)

    with duckdb.connect() as connection:
        data = connection.read_csv(
            str(OUTPUT_PATH),
            header=True,
            columns=COLUMN_TYPES,
            auto_detect=False,
        )
        write_deltalake(DELTA_PATH, data, mode="error")

    table = DeltaTable(DELTA_PATH)
    if table.count() != row_count:
        raise ValueError("The Delta row count does not match the CSV.")

    reset_results()
    print(f"Delta table: {DELTA_PATH}")
    print(f"Version: {table.version()}")
    print(f"Rows: {table.count():,}; columns: {len(table.schema().fields)}")
    print("Started a new results.csv for this table.")


if __name__ == "__main__":
    try:
        ingest()
    except (OSError, ValueError, csv.Error, duckdb.Error, DeltaError) as error:
        print(f"Import failed: {error}", file=sys.stderr)
        sys.exit(1)
