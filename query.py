"""Query current and historical Delta Lake data with DuckDB's delta extension."""

import argparse
import json
import sys
from pathlib import Path

import duckdb
from deltalake import DeltaTable
from deltalake.exceptions import DeltaError

from results import save_result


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


def same_rows(connection: duckdb.DuckDBPyConnection, left: str, right: str) -> bool:
    """Compare all values and duplicate counts, regardless of row order."""
    differences = connection.execute(f"""
        SELECT count(*) FROM (
            (({left}) EXCEPT ALL ({right}))
            UNION ALL
            (({right}) EXCEPT ALL ({left}))
        )
    """).fetchall()[0][0]
    return differences == 0


def validate_data(connection: duckdb.DuckDBPyConnection) -> None:
    if DeltaTable(DELTA_PATH).version() < 4:
        raise ValueError("Validation needs versions 0-4. Run all four transformations first.")

    schemas = []
    counts = []
    for version in range(5):
        table = DeltaTable(DELTA_PATH, version=version)
        schemas.append(json.loads(table.schema().to_json())["fields"])
        connection.sql(
            "SELECT * FROM delta_scan(?, version => ?)",
            params=[DELTA_PATH.as_posix(), version],
        ).create_view(f"taxi_v{version}")
        counts.append(connection.execute(f"""
            SELECT count(*), count(*) FILTER (WHERE vendorid = -1)
            FROM taxi_v{version}
        """).fetchall()[0])

    expected_note = {"name": "note", "type": "string", "nullable": True, "metadata": {}}
    add_column_ok = (
        counts[0] == counts[1] == (500_000, 0)
        and len(schemas[0]) == 21
        and schemas[1] == schemas[0] + [expected_note]
        and connection.execute("SELECT count(note) FROM taxi_v1").fetchall()[0][0] == 0
        and same_rows(connection, "SELECT * EXCLUDE (note) FROM taxi_v1", "SELECT * FROM taxi_v0")
    )
    drop_column_ok = (
        counts[2] == counts[1] == (500_000, 0)
        and schemas[1] == schemas[0] + [expected_note]
        and schemas[2] == schemas[0]
        and same_rows(connection, "SELECT * FROM taxi_v2", "SELECT * EXCLUDE (note) FROM taxi_v1")
    )
    add_rows_ok = (
        counts[2] == (500_000, 0)
        and counts[3] == (500_010, 10)
        and schemas[3] == schemas[2]
        and same_rows(
            connection,
            "SELECT * FROM taxi_v3 WHERE vendorid IS DISTINCT FROM -1",
            "SELECT * FROM taxi_v2",
        )
        and same_rows(
            connection,
            "SELECT * FROM taxi_v3 WHERE vendorid = -1",
            """SELECT * REPLACE (-1::BIGINT AS vendorid) FROM taxi_v2
               ORDER BY tpep_pickup_datetime, tpep_dropoff_datetime,
                        passenger_count, trip_distance, total_amount
               LIMIT 10""",
        )
    )
    delete_rows_ok = (
        counts[3] == (500_010, 10)
        and counts[4] == (500_000, 0)
        and schemas[4] == schemas[3]
        and same_rows(
            connection,
            "SELECT * FROM taxi_v4",
            "SELECT * FROM taxi_v3 WHERE vendorid IS DISTINCT FROM -1",
        )
    )

    checks = [
        ("add-column", add_column_ok),
        ("drop-column", drop_column_ok),
        ("add-rows", add_rows_ok),
        ("delete-rows", delete_rows_ok),
    ]
    for version_before, (operation, passed) in enumerate(checks):
        version_after = version_before + 1
        save_result(
            f"validate-{operation}", version_before, version_after,
            counts[version_before][0], counts[version_after][0],
            len(schemas[version_before]), len(schemas[version_after]),
            validation_ok=passed,
        )
        print(f"{operation}: {'OK' if passed else 'FAIL'}")

    print("Full validation results saved to results.csv (no operation times measured here).")
    if not all(passed for _, passed in checks):
        raise ValueError("Data validation failed. Check the FAIL results above.")
    print("All checks passed: original values and duplicate counts are preserved.")


def query(history: bool = False, validate: bool = False) -> None:
    if not (DELTA_PATH / "_delta_log").is_dir():
        raise FileNotFoundError("Delta table not found. Run ingest.py first.")

    with duckdb.connect() as connection:
        connection.execute("INSTALL delta")
        connection.execute("LOAD delta")
        connection.table_function("delta_scan", [DELTA_PATH.as_posix()]).create_view("taxi")

        if validate:
            validate_data(connection)
            return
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--history", action="store_true", help="Show the time travel demonstration for versions 0-4.")
    mode.add_argument("--validate", action="store_true", help="Compare all data and schemas between versions 0-4 and save the results.")
    args = parser.parse_args()
    try:
        query(history=args.history, validate=args.validate)
    except (OSError, ValueError, duckdb.Error, DeltaError) as error:
        print(f"Query failed: {error}", file=sys.stderr)
        sys.exit(1)
