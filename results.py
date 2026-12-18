"""Save measurements and validation results in the project directory."""

import csv
from pathlib import Path


RESULTS_PATH = Path(__file__).resolve().parent / "results.csv"
FIELDS = (
    "operation",
    "version_before",
    "version_after",
    "duration_ms",
    "rows_before",
    "rows_after",
    "columns_before",
    "columns_after",
    "validation_ok",
)


def reset_results() -> None:
    with RESULTS_PATH.open("w", encoding="utf-8", newline="") as output:
        csv.DictWriter(output, fieldnames=FIELDS).writeheader()


def save_result(
    operation: str,
    version_before: int,
    version_after: int,
    rows_before: int,
    rows_after: int,
    columns_before: int,
    columns_after: int,
    duration_ms: float | None = None,
    validation_ok: bool = True,
) -> None:
    row = {
        "operation": operation,
        "version_before": str(version_before),
        "version_after": str(version_after),
        "duration_ms": "" if duration_ms is None else f"{duration_ms:.3f}",
        "rows_before": rows_before,
        "rows_after": rows_after,
        "columns_before": columns_before,
        "columns_after": columns_after,
        "validation_ok": str(validation_ok).lower(),
    }
    rows = []
    if RESULTS_PATH.exists():
        with RESULTS_PATH.open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))

    # Repeating the same validation replaces its result instead of duplicating it.
    key = ("operation", "version_before", "version_after")
    rows = [saved for saved in rows if any(saved[field] != row[field] for field in key)]
    rows.append(row)
    with RESULTS_PATH.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
