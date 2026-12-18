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
row and exactly 500,000 data rows. Column types and values will be checked during
the Delta Lake import in the next project step.

Internet access is needed for the first download. Later runs validate and reuse
the local CSV without a network request. An incomplete or invalid download is
discarded. An existing invalid CSV is left untouched and reported as an error;
move it aside before retrying the download.

The `data/raw/` directory is ignored. Leave the downloaded CSV out of the submission
ZIP; it can be recreated by running the script.
