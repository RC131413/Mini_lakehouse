"""Download and validate the local NYC Yellow Taxi CSV sample."""

import csv
import shutil
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


SAMPLE_ROWS = 500_000
DATASET_URL = "https://data.cityofnewyork.us/resource/uacg-pexx.csv"
OUTPUT_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "raw"
    / "yellow_taxi_2016_sample.csv"
)
EXPECTED_COLUMNS = (
    "vendorid",
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "passenger_count",
    "trip_distance",
    "pickup_longitude",
    "pickup_latitude",
    "ratecodeid",
    "store_and_fwd_flag",
    "dropoff_longitude",
    "dropoff_latitude",
    "payment_type",
    "fare_amount",
    "extra",
    "mta_tax",
    "tip_amount",
    "tolls_amount",
    "improvement_surcharge",
    "total_amount",
    "pulocationid",
    "dolocationid",
)


def validate_csv(path: Path) -> int:
    """Require the original columns, complete rows and the expected sample size."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True)
        if tuple(next(reader, ())) != EXPECTED_COLUMNS:
            raise ValueError(f"Unexpected CSV columns in {path}.")

        row_count = 0
        for row_count, row in enumerate(reader, start=1):
            if len(row) != len(EXPECTED_COLUMNS):
                raise ValueError(f"Invalid column count in data row {row_count}.")

    if row_count != SAMPLE_ROWS:
        raise ValueError(f"Expected {SAMPLE_ROWS:,} rows, found {row_count:,}.")
    return row_count


def download_dataset() -> None:
    if OUTPUT_PATH.exists():
        row_count = validate_csv(OUTPUT_PATH)
        print(f"Using existing CSV: {OUTPUT_PATH}")
    else:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        partial_path = OUTPUT_PATH.with_suffix(".csv.part")
        query = urlencode({"$limit": SAMPLE_ROWS, "$order": ":id"})
        request = Request(
            f"{DATASET_URL}?{query}",
            headers={"User-Agent": "MiniLakehouse/1.0"},
        )
        print(f"Downloading {SAMPLE_ROWS:,} taxi trips from NYC Open Data...", flush=True)
        try:
            with urlopen(request, timeout=120) as response:
                with partial_path.open("wb") as destination:
                    shutil.copyfileobj(response, destination, length=1024 * 1024)
            row_count = validate_csv(partial_path)
            partial_path.replace(OUTPUT_PATH)
        finally:
            partial_path.unlink(missing_ok=True)
        print(f"Saved CSV: {OUTPUT_PATH}")

    size_mb = OUTPUT_PATH.stat().st_size / 1_000_000
    print(f"Validated: {row_count:,} rows, {len(EXPECTED_COLUMNS)} columns, {size_mb:.2f} MB.")


if __name__ == "__main__":
    try:
        download_dataset()
    except (OSError, ValueError, csv.Error) as error:
        print(f"Dataset preparation failed: {error}", file=sys.stderr)
        sys.exit(1)
