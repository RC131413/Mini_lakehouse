"""Query current and historical Delta Lake data with DuckDB's delta extension."""

import argparse
import sys
from pathlib import Path

import duckdb
from deltalake import DeltaTable
from deltalake.exceptions import DeltaError


DELTA_PATH = Path(__file__).resolve().parent / "data" / "delta" / "yellow_taxi"


def show_history(connection: duckdb.DuckDBPyConnection) -> None:
    latest_version = DeltaTable(DELTA_PATH).version()
    if latest_version < 4:
        print("The history demo needs versions 0-4. Run add-column, drop-column, add-rows and delete-rows first.")
        return

    summary_queries = []
    for version in range(5):
        snapshot = connection.sql(
            "SELECT * FROM delta_scan(?, version => ?)",
            params=[DELTA_PATH.as_posix(), version],
        )
        snapshot.create_view(f"taxi_v{version}")
        has_note = "true" if "note" in snapshot.columns else "false"
        summary_queries.append(f"""
            SELECT
                {version} AS version,
                count(*) AS trip_count,
                {len(snapshot.columns)} AS column_count,
                {has_note} AS has_note,
                count(*) FILTER (WHERE vendorid = -1) AS demo_trip_count
            FROM taxi_v{version}
        """)

    print("Historical versions 0-4:", flush=True)
    connection.sql(" UNION ALL ".join(summary_queries)).order("version").show()

    print(f"Demo trips: version 3 versus current version {latest_version}:", flush=True)
    connection.sql("""
        SELECT 'version 3' AS snapshot, count(*) AS demo_trip_count
        FROM taxi_v3 WHERE vendorid = -1
        UNION ALL
        SELECT 'current' AS snapshot, count(*) AS demo_trip_count
        FROM taxi WHERE vendorid = -1
    """).show()

    print("Demo trips still readable in version 3:", flush=True)
    connection.sql("""
        SELECT vendorid, tpep_pickup_datetime, passenger_count, trip_distance, total_amount
        FROM taxi_v3
        WHERE vendorid = -1
        ORDER BY tpep_pickup_datetime, tpep_dropoff_datetime,
                 passenger_count, trip_distance, total_amount
        LIMIT 10
    """).show()

    print("The note column still readable in version 1:", flush=True)
    connection.sql("""
        SELECT tpep_pickup_datetime, trip_distance, total_amount, note
        FROM taxi_v1
        ORDER BY tpep_pickup_datetime, tpep_dropoff_datetime,
                 passenger_count, trip_distance, total_amount
        LIMIT 5
    """).show()


def query(history: bool = False) -> None:
    if not (DELTA_PATH / "_delta_log").is_dir():
        raise FileNotFoundError("Delta table not found. Run ingest.py first.")

    with duckdb.connect() as connection:
        connection.execute("INSTALL delta")
        connection.execute("LOAD delta")
        connection.table_function("delta_scan", [DELTA_PATH.as_posix()]).create_view("taxi")

        if history:
            show_history(connection)
            return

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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Show the time travel demonstration for versions 0-4.")
    args = parser.parse_args()
    try:
        query(history=args.history)
    except (OSError, duckdb.Error, DeltaError) as error:
        print(f"Query failed: {error}", file=sys.stderr)
        sys.exit(1)
