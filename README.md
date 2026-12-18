# Mini lakehouse

A local Delta Lake and DuckDB project demonstrating schema evolution and time travel.

## Download the dataset

Run from the project directory on Windows (Python 3.13):

```powershell
.\.venv\Scripts\python.exe download_dataset.py
```

On another computer, first create the environment with `python -m venv .venv`.
The downloader uses only the Python standard library, so no packages are needed
for this step.

The script downloads 500,000 rows from
[2016 Yellow Taxi Trip Data on NYC Open Data](https://data.cityofnewyork.us/Transportation/2016-Yellow-Taxi-Trip-Data/uacg-pexx/about_data)
to `data/raw/yellow_taxi_2016_sample.csv`, keeping all 21 original columns.
It orders the sample by the source row identifier (`:id`); this is not a random
or representative sample of the whole year. The public source can change over time.

The CSV is checked for the expected column names, the number of fields in each
row and exactly 500,000 data rows. Column types are assigned during the Delta Lake
import described below.

Internet access is needed for the first download. Later runs validate and reuse
the local CSV without a network request. An incomplete or invalid download is
discarded. An existing invalid CSV is left untouched and reported as an error;
move it aside before retrying the download.

The `data/raw/` directory is ignored. Leave the downloaded CSV out of the submission
ZIP; it can be recreated by running the script.

## Import into Delta Lake

After downloading the CSV, install the dependencies and run the import:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe ingest.py
```

DuckDB reads the CSV with explicit column types and passes the data directly to
`deltalake`, which creates the table at `data/delta/yellow_taxi/`. PyArrow is not
needed. All 21 original columns are kept:

- Dates and times: `TIMESTAMP` (without a time zone).
- Counts and numeric codes: `BIGINT`.
- Distances and coordinates: `DOUBLE`.
- Monetary values: `DECIMAL(12,2)`.
- The text flag and location identifiers: `VARCHAR`.

Empty CSV fields become `NULL`. Rows are not filtered or deduplicated.
The script checks that the table has the same number of rows as the CSV and prints
its path, version, row count and column count. The initial table version is `0`.

The table directory contains Parquet data files and the `_delta_log/` transaction
log. It is generated locally and ignored; leave it out of the submission ZIP.
The import stops if the target directory already exists, so rerunning it cannot
overwrite a table or its history.

## Query the Delta Lake table

```powershell
.\.venv\Scripts\python.exe query.py
```

The script installs and loads DuckDB's `delta` extension, then uses `delta_scan`
to read the current Delta table directly. The extension is downloaded on first
use, which requires internet access; later runs reuse the installed extension.
It is a DuckDB extension, not another package in `requirements.txt`.

The output contains the trip count, average distance in miles, average total
amount in USD, five example trips and a breakdown by payment type code.
The queries include all rows, including unusual source values; no cleaning is
performed. They read the table without changing its data or history.

## Add a column and measure its execution time

```powershell
.\.venv\Scripts\python.exe transform.py add-column
```

Running `transform.py` without an argument also selects `add-column`.

The script uses `deltalake` to add a nullable text column named `note`. This creates
a new table version. Existing rows have `NULL` in the new column; the existing
Parquet files do not need to be rewritten.

`time.perf_counter()` measures only the `add_columns` call, with the result printed
in milliseconds. Opening the table and validating the result are outside the
measurement. The printed time is a single local measurement, not an average.

Before and after the operation, the script checks the row count and SHA-256 hashes
of the active Parquet files. It also checks that the column count increases by one.
If `note` already exists, the operation is skipped without creating another version
or reporting a new execution time. You can still run `query.py` after the change.

## Remove the column and measure its execution time

After adding `note`, run:

```powershell
.\.venv\Scripts\python.exe transform.py drop-column
```

The installed `deltalake` version does not expose a direct drop-column operation.
The script reads the current Delta table through DuckDB's `delta` extension,
selects all columns except `note`, and writes the result using `deltalake` with
`mode="overwrite"` and `schema_mode="overwrite"`.

This rewrites the current data into new Parquet files and creates a new version
in the existing table history. It does not delete the table or its transaction
log. The old Parquet files remain available for reading earlier versions.

The printed time measures the `write_deltalake` call, including reading and
rewriting the data and committing the change. Installing/loading the extension,
preparing the query and validating the result are outside the measurement.
This is different work from the metadata-only column addition.

The script checks that only `note` disappears, the row count stays the same, and
historical Parquet file hashes are unchanged. If `note` is absent, it skips the
operation without creating a new version or reporting another execution time.

## Add rows and measure the append time

```powershell
.\.venv\Scripts\python.exe transform.py add-rows
```

The script copies ten trips from the current table and sets their `vendorid` to
`-1`. These are demo rows, not additional records downloaded from NYC Open Data.
The negative vendor identifier is a marker for finding and later deleting them;
it is not a real taxi vendor code. All other values and the current table schema
are preserved, including `note` if that column is still present.

DuckDB prepares the ten rows in a temporary in-memory table before the timer
starts. The script then calls `write_deltalake(..., mode="append")`. The printed
time covers writing the ten rows to a new Parquet file and committing the new
Delta version; extension setup, row preparation and validation are excluded.

The script checks that the row count increases by ten, the schema stays the same,
and the original Parquet files remain active with unchanged contents. Following
the previous steps, the row count changes from 500,000 to 500,010.
If any rows with `vendorid = -1` already exist, the operation is skipped without
creating another version or reporting another execution time.

## Delete the demo rows and measure the operation time

After running `add-rows`, run:

```powershell
.\.venv\Scripts\python.exe transform.py delete-rows
```

The script counts the demo rows with `vendorid = -1`, then removes them with
`DeltaTable.delete("vendorid = -1")`. The timer measures only the `delete` call;
opening the table, counting the demo rows, extension setup and validation are
outside the measurement. Following the previous steps, the row count changes
from 500,010 back to 500,000 and the table gets another version.

Delta Lake removes the matching rows from the current table. If a Parquet file
contains only matching rows, it can be removed from the active file list without
rewriting the other files. Files containing a mix of matching and remaining rows
may need to be rewritten. Historical files are retained for time travel.

The script checks the expected row count decrease, absence of demo rows, unchanged
schema and unchanged historical Parquet file contents. A repeated `delete-rows`
is skipped when no demo rows remain, without creating a new version or reporting
another execution time.

## Query earlier versions (time travel)

After completing the four transformations in order, run:

```powershell
.\.venv\Scripts\python.exe query.py --history
```

The history demonstration uses DuckDB's `delta_scan(..., version => N)` to query
the earlier snapshots directly. `deltalake` is used only to check the latest
version number; all displayed data and counts are read by DuckDB.

The output includes:

- Versions 0-4 with their actual row counts, column counts, presence of `note`,
  and counts of demo rows (`vendorid = -1`).
- A comparison of the demo row count in version 3 and the current version.
- The ten demo trips read from version 3, even after their deletion.
- Five rows from version 1 including `note`, even after the column was removed.
  Its historical values are `NULL` because no notes were entered.

For the documented sequence, the expected states are:

| Version | Operation | Rows | Columns | `note` present | Demo rows |
| --- | --- | ---: | ---: | --- | ---: |
| 0 | Import CSV | 500,000 | 21 | No | 0 |
| 1 | Add `note` | 500,000 | 22 | Yes | 0 |
| 2 | Remove `note` | 500,000 | 21 | No | 0 |
| 3 | Add demo trips | 500,010 | 21 | No | 10 |
| 4 | Delete demo trips | 500,000 | 21 | No | 0 |

This demonstration expects the four transformations in the order shown above;
before version 4 exists, it prints a message asking you to complete them. These
queries only read history: they do not restore an old snapshot, change any data
or create another Delta version. Retain the old Parquet and transaction log files
so that historical versions remain readable.

Running `query.py` without `--history` still shows the current-table summaries.
