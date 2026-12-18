# Mini Lakehouse

A local data engineering project demonstrating **schema evolution** and **time
travel** with Delta Lake and DuckDB. It imports a public taxi dataset, changes
the table, measures operation times and verifies that the original data remains
correct. Everything runs through Python console scripts on a local CPU.

## What the project demonstrates

- Importing CSV into a Delta Lake table stored as Parquet files.
- Adding and removing a column while keeping earlier table versions readable.
- Appending and deleting ten demo trips.
- Querying current and historical data with DuckDB's `delta` extension.
- Comparing schemas, row counts, values and duplicate counts after each change.
- Exporting operation measurements and validation results to `results.csv`.

## Requirements and installation

The project has been tested on **Windows x64 with Python 3.13**. The commands
below use PowerShell and should be run from the project directory.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `.venv` already exists, skip its creation. These commands use the virtual
environment directly, so activating it is optional.

| Dependency | Version | Role |
| --- | --- | --- |
| `deltalake` | 1.7.0 | Create and modify Delta tables and inspect their metadata |
| `duckdb` | 2.0.1 | Read typed CSV data and run SQL against Delta tables |

The DuckDB `delta` extension is installed automatically by the scripts that need
it. It is an extension of DuckDB, not another Python package in
`requirements.txt`. PyArrow is not required by this implementation.

Internet access is needed to install dependencies, download the dataset and
install the extension for the first time. After that, the scripts reuse the
local files and installed extension. No API key, account or database server is
needed.

## Run the complete demonstration

Start with no table at `data/delta/yellow_taxi/`. If it already exists, use the
[repeat procedure](#repeat-the-demonstration) first. Run the four transformations
**once, in the order below**, because the history demonstration and full
validation expect versions 0-4 from this sequence.

```powershell
.\.venv\Scripts\python.exe download_dataset.py
.\.venv\Scripts\python.exe ingest.py
.\.venv\Scripts\python.exe transform.py add-column
.\.venv\Scripts\python.exe transform.py drop-column
.\.venv\Scripts\python.exe transform.py add-rows
.\.venv\Scripts\python.exe transform.py delete-rows
.\.venv\Scripts\python.exe query.py
.\.venv\Scripts\python.exe query.py --history
.\.venv\Scripts\python.exe query.py --validate
```

The download is skipped when a valid local CSV already exists. Import creates
the initial Delta table and starts a fresh `results.csv`. Each transformation
prints its measured time and saves a result. The final validation prints four
`OK` or `FAIL` results and saves them in the same CSV.

The expected table states are:

| Version | Operation | Rows | Columns | `note` present | Demo trips |
| --- | --- | ---: | ---: | --- | ---: |
| 0 | Import CSV | 500,000 | 21 | No | 0 |
| 1 | Add `note` | 500,000 | 22 | Yes | 0 |
| 2 | Remove `note` | 500,000 | 21 | No | 0 |
| 3 | Append demo trips | 500,010 | 21 | No | 10 |
| 4 | Delete demo trips | 500,000 | 21 | No | 0 |

## Project structure

```text
Mini_lakehouse/
|-- download_dataset.py      Download and validate the source CSV
|-- ingest.py                Create the initial Delta table
|-- transform.py             Change columns and rows; measure operation times
|-- query.py                 Current queries, time travel and full validation
|-- results.py               Shared CSV export functions
|-- requirements.txt         Python dependencies with pinned versions
|-- README.md
|-- .gitignore
|-- results.csv              Generated measurements and validation results
`-- data/
    |-- raw/
    |   `-- yellow_taxi_2016_sample.csv
    `-- delta/
        `-- yellow_taxi/
            |-- _delta_log/
            `-- part-*.parquet
```

`data/` and `results.csv` are created by the scripts. Downloaded source data and
generated Delta tables are ignored by `.gitignore`.

## Dataset and column types

The source is [2016 Yellow Taxi Trip Data on NYC Open Data](https://data.cityofnewyork.us/Transportation/2016-Yellow-Taxi-Trip-Data/uacg-pexx/about_data).
The downloader requests **500,000 rows with all 21 original columns** from the
[CSV API endpoint](https://data.cityofnewyork.us/resource/uacg-pexx.csv), using
`$limit=500000` and `$order=:id`.

The local CSV is approximately 102 MB. It is an ordered sample, not a random or
representative sample of the whole year. The public source can change over time.
The downloader checks column names, the number of fields in every row and the
exact sample size. An incomplete or invalid new download is discarded; an
existing invalid CSV is reported without being overwritten.

`ingest.py` uses DuckDB to read the CSV with explicit types, then passes the data
directly to `deltalake` for writing:

| Columns | Type used during import |
| --- | --- |
| `vendorid`, `passenger_count`, `ratecodeid`, `payment_type` | `BIGINT` |
| `tpep_pickup_datetime`, `tpep_dropoff_datetime` | `TIMESTAMP`, without a time zone |
| `trip_distance`, `pickup_longitude`, `pickup_latitude`, `dropoff_longitude`, `dropoff_latitude` | `DOUBLE` |
| `fare_amount`, `extra`, `mta_tax`, `tip_amount`, `tolls_amount`, `improvement_surcharge`, `total_amount` | `DECIMAL(12,2)` |
| `store_and_fwd_flag`, `pulocationid`, `dolocationid` | `VARCHAR` |

Empty fields become `NULL`. Original rows are not filtered, cleaned or
deduplicated. Query summaries include unusual source values as well. Distances
are expressed in miles and monetary amounts in USD.

## How the table works

The Delta table is the entire `data/delta/yellow_taxi/` directory. Parquet files
hold data, while `_delta_log/` records the schema and which files belong to each
version. Multiple Parquet files in this directory still form one logical table.

The main data flow is:

```text
NYC Open Data -> local CSV -> DuckDB reads typed data -> deltalake writes the table

Delta table -> transform.py -> new table versions
Delta table -> DuckDB delta extension -> SQL results in the console
Transformations and full validation -> results.csv
```

| Operation | Implementation | Effect on Parquet files |
| --- | --- | --- |
| `add-column` | `DeltaTable.alter.add_columns(...)` adds nullable text column `note` | Changes metadata; existing files are unchanged |
| `drop-column` | Read all columns except `note`, then write with `mode="overwrite"` and `schema_mode="overwrite"` | Writes new files without the column; old files remain for history |
| `add-rows` | `write_deltalake(..., mode="append")` | Adds a file containing ten demo trips |
| `delete-rows` | `DeltaTable.delete("vendorid = -1")` | Removes matching data from the current snapshot; historical files are retained |

The installed `deltalake` version does not expose a direct drop-column operation,
so this project implements it by rewriting the data. Deleting rows can remove a
whole file from the active snapshot when all its rows match. A file containing
both matching and remaining rows may need to be rewritten.

Each performed transformation creates a new Delta version. The scripts do not
remove historical files or run `VACUUM`.

### Why `vendorid = -1`?

The append step copies ten trips from the current table and changes only their
`vendorid` to `-1`. This is a demo marker, not a real vendor code or an additional
download from the public source. It lets the project identify and delete exactly
the added trips without introducing another column.

The ten trips are prepared in an in-memory DuckDB table before measuring the
append. All other values and the current schema are preserved, including `note`
if it is present.

## Queries and time travel

| Command | Output |
| --- | --- |
| `query.py` | Current trip count, average distance, average total amount, five example trips and a breakdown by payment type code |
| `query.py --history` | Versions 0-4, their row and column counts, demo row counts and historical data examples |
| `query.py --validate` | Full integrity checks for the four transitions, also exported to `results.csv` |

Use the virtual environment's Python executable before each command, as shown
in the complete demonstration. `--history` and `--validate` are separate modes
and cannot be combined in one invocation.

Time travel uses the version parameter of DuckDB's `delta_scan`, for example:

```sql
SELECT vendorid, tpep_pickup_datetime, total_amount
FROM delta_scan('data/delta/yellow_taxi', version => 3)
WHERE vendorid = -1;
```

The script passes the absolute table path. After deletion, version 3 still
returns the ten demo trips while the current version returns none. Version 1
still exposes `note`, with `NULL` values because no notes were entered, even
though the column was removed in version 2.

These queries read earlier snapshots without restoring them or creating another
Delta version. Ordinary queries and `--history` only print output. `--validate`
also writes its check results to the CSV.

## Integrity validation

Transformations perform checks immediately after their operation, including row
counts, expected schema changes and SHA-256 hashes of existing or historical
Parquet files.

`query.py --validate` then checks the complete documented sequence:

| Check | Expected result |
| --- | --- |
| Add column | Original data is unchanged; only nullable string column `note` is added, containing `NULL` |
| Remove column | Only `note` disappears; remaining values and original column definitions are preserved |
| Add rows | Original data is unchanged; exactly ten correctly marked copies are added |
| Delete rows | Only the marked trips disappear; all remaining values and column definitions are preserved |

Value comparisons use `EXCEPT ALL` in both directions. Row order is ignored,
but duplicate counts are preserved: equal row counts alone are not considered
proof of equal data. Reading the historical snapshots also exercises the old
Parquet files.

Successful full validation prints four `OK` results and exits with code `0`.
A failed comparison prints `FAIL`, saves `validation_ok=false` for that check
and exits with code `1`. Validation requires versions 0-4 to exist and does not
rerun or modify the transformations.

## Measurements and `results.csv`

Each transformation uses `time.perf_counter()` and reports milliseconds. The
timer surrounds only its Delta operation call. Table opening, extension setup,
input preparation, validation and CSV export are outside the measurement.

The removal of `note` includes reading and rewriting the dataset; adding `note`
only changes metadata. The four measurements therefore represent different
amounts of work. They are individual local runs, not averages or a general
performance comparison between database systems.

The CSV is saved beside the Python scripts with this header:

```csv
operation,version_before,version_after,duration_ms,rows_before,rows_after,columns_before,columns_after,validation_ok
```

After the full sequence it contains eight records:

- Four operation records: `add-column`, `drop-column`, `add-rows`, `delete-rows`.
  Their times match the console output. `validation_ok=true` means the immediate
  checks in that transformation passed.
- Four full-validation records, prefixed with `validate-`. These describe the
  value and schema comparisons performed by `query.py --validate`. Their
  `duration_ms` fields are empty because no transformation is timed again.

A repeated check replaces the record for the same operation and version pair.
Skipped transformations do not create measurements. A successful new import
clears the CSV for the next demonstration; save a copy beforehand if you want
to keep previous measurements.

## Repeat the demonstration

1. Keep `data/raw/yellow_taxi_2016_sample.csv`; downloading it again is unnecessary.
2. Save the current `results.csv` elsewhere if you want to retain its measurements.
3. Remove the entire generated directory `data/delta/yellow_taxi/`, including its
   Parquet files and `_delta_log/`. This discards that local table and its history.
4. Repeat the commands starting with `ingest.py`. It creates a new version 0 and
   resets `results.csv`.

Do not delete individual log entries to undo operations. The import intentionally
refuses to overwrite an existing table.

Immediate repeats are handled without new versions: adding an existing `note`,
removing an absent `note`, appending when marked trips already exist, or deleting
when none remain is skipped. Performing extra changes after the opposite
operation can create additional versions; restart the table for another clean
versions 0-4 demonstration.

## Troubleshooting

| Situation | What to do |
| --- | --- |
| CSV is missing | Run `download_dataset.py` before `ingest.py` |
| Existing CSV fails validation | Move the invalid CSV aside and run the downloader again |
| Import reports that the table already exists | Keep the current table, or follow the repeat procedure for a fresh run |
| DuckDB cannot install `delta` | Connect to the internet for the first extension installation and retry |
| History or validation needs versions 0-4 | Complete the four transformations in the documented order |
| Full validation reports `FAIL` | Check the reported transition and `results.csv`; confirm the operation order and whether data was modified outside the scripts |

The history and validation modes are tailored to this dataset and sequence,
including the expected 500,000 original rows and ten demo trips. They are not
general validators for arbitrary Delta tables. Keep historical files available
for the time travel demonstration.

