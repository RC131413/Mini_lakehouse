"""Query the local Delta Lake table with DuckDB's delta extension."""

import sys
from pathlib import Path

import duckdb


DELTA_PATH = Path(__file__).resolve().parent / "data" / "delta" / "yellow_taxi"


def query() -> None:
    if not (DELTA_PATH / "_delta_log").is_dir():
        raise FileNotFoundError("Delta table not found. Run ingest.py first.")

    with duckdb.connect() as connection:
        connection.execute("INSTALL delta")
        connection.execute("LOAD delta")
        connection.table_function("delta_scan", [DELTA_PATH.as_posix()]).create_view("taxi")

        print("Trip summary:", flush=True)
        connection.sql("""
            SELECT
                count(*) AS trip_count,
                round(avg(trip_distance), 2) AS avg_distance_miles,
                round(avg(total_amount), 2) AS avg_total_amount_usd
            FROM taxi
        """).show()

        print("Five example trips:", flush=True)
        connection.sql("""
            SELECT
                tpep_pickup_datetime,
                tpep_dropoff_datetime,
                passenger_count,
                trip_distance,
                total_amount
            FROM taxi
            ORDER BY tpep_pickup_datetime, tpep_dropoff_datetime,
                     passenger_count, trip_distance, total_amount
            LIMIT 5
        """).show()

        print("Trips by payment type:", flush=True)
        connection.sql("""
            SELECT
                payment_type,
                count(*) AS trip_count,
                round(avg(total_amount), 2) AS avg_total_amount_usd
            FROM taxi
            GROUP BY payment_type
            ORDER BY payment_type
        """).show()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        query()
    except (OSError, duckdb.Error) as error:
        print(f"Query failed: {error}", file=sys.stderr)
        sys.exit(1)
