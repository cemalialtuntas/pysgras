# Outputs

This chapter lists what each command and each example notebook writes, where, and in which format. Relative
folders are taken from the working folder. All tables are Parquet files compressed with zstd. They can be read
with PySGRAS (`pysgras.read_points`, `pysgras.read_table`), with pandas or pyarrow, or with any other Parquet
reader.

## Commands

| Command | Output | Format |
|---------------------------------------------------|------------------------------------------------------------|----------------------------------------------|
| `pysgras extract` (Level 1) | `<out>/mission=HydroGNSS/sat_id=<HG1 or HG2>/year=<yyyy>/month=<m>/<granule>.parquet` and `<out>/_manifest.sqlite` | Parquet, one file per granule; SQLite manifest |
| `pysgras extract --table coherent` | the same layout with the 25 Hz coherent-channel table | Parquet |
| `pysgras extract --product l2-...` or `l3-ssm` | `<out>/<table>/mission=HydroGNSS/sat_id=.../year=.../month=.../<granule>.parquet` and `<out>/_manifest_<table>.sqlite` | Parquet |
| `pysgras extract --product l3-ft` or `l3-fb` | `<out>/<table>/<item>.nc` and the manifest | NetCDF, one file per day (FT) or month (FB) |
| `pysgras read --out FILE` | one granule as a table | one Parquet file |
| `pysgras join --out FILE` | Level 1 rows with the product columns | one Parquet file |
| `pysgras calib --out FOLDER` | one table per calibration file | Parquet |
| `pysgras index` | `data/index/<sat>/<yyyy-mm>/<granule>.parquet`, about 100 KB per granule | Parquet |
| `pysgras passes --out FILE` | tracks crossing an area | CSV |
| `pysgras get`, `pysgras mirror`, product extraction | `data/raw/<granule>/<file name>` (local mirror) | the original product files |
| `pysgras ref smap` | `data/reference/smap/smap_<product>_<yyyymmdd>.parquet` | Parquet, one file per day |
| `pysgras ref uscrn` | `data/reference/uscrn/uscrn_daily.parquet` | Parquet |
| `pysgras ref era5land` | `data/reference/era5land/era5land_daily.parquet`, request files in `raw/` | Parquet |
| `pysgras benchmark` | `benchmarks/results/bench_<time>.csv` and a `.json` with the environment | CSV, JSON |
| `pysgras sample` | `data/sample` or `data/sample-real` | the sample folders |

The folder names `mission=`, `sat_id=`, `year=` and `month=` are Hive partitions: readers that filter on them
open only the matching folders, and pyarrow and pandas turn them into columns. Each table name of the Level 2
products (`l2_ssm`, `l2_ft`, `l2_si_low`, `l2_si_high`, `l2_fb`, `l2_sws`) is given in [Level 2 and Level 3
products](l2-l3.md).

Files are written under a temporary name first and renamed when complete, so a reader never sees a part of a
file, and a stopped run leaves no broken file behind.

## Content of the tables

| Table | Columns | Described in |
|----------------|------------------------------------------------------------|----------------------------------------|
| Level 1 points | the point table, one row per second, track, signal and polarization | [Canonical schema](schema.md) |
| coherent channel | 25 Hz samples with time, position, coherence and amplitudes | [Canonical schema](schema.md) |
| calibration | direct-signal power and blackbody values per epoch | [Canonical schema](schema.md) |
| Level 2 products | the shared key columns and the product columns | [Level 2 and Level 3 products](l2-l3.md) |
| track index | per track: epoch counts, latitude, longitude and time ranges, transmitter ids, a coarse path | [Track index and passes](track-index.md) |
| reference data | date, position and value per cell or station | [Reference data](reference-data.md) |

Every table written by PySGRAS carries in its Parquet metadata the version of the table format and of the
package (`pysgras.read_schema_version(path)`), and the Level 1 tables also the attributes of the source granule:
processor versions and flag thresholds (`pysgras.io.read_granule_attrs(path)`).

## Manifest

The manifest of an extraction folder is a small SQLite database with one row per granule or file:

| Column | Content |
|------------|------------------------------------------------------------|
| `granule_id` | the granule or product file |
| `status` | `done` (rows written), `empty` (nothing inside the area or no retrieval), `missing` (not on the server), `failed` |
| `n_points` | rows written |
| `bytes` | bytes read from the server |
| `seconds` | time of the granule |
| `message` | error text of a failed granule |
| `updated` | time of the last change |

It can be read with any SQLite tool or with `pandas.read_sql("SELECT * FROM granules", sqlite3.connect(path))`.

## Example notebooks

| Notebook | Writes |
|------------|------------------------------------------------------------|
| 01 to 05 | figures as PNG and PDF (300 dpi) in `data/examples/figures/` |
| 02 | with an account: `data/examples/extract_aus/points`, `products` and `raw` (a mirror of the Level 2 files) |

The figures made from the synthetic sample carry the text "synthetic sample data" in the lower right corner.

## Messages and exit codes

The commands print their progress to the terminal; `-v` gives more detail.

| Exit code | Meaning |
|------------|------------------------------------------------------------|
| 0 | success; also a run that finds nothing to do, such as a second run of a finished extraction |
| 1 | an error: a file not found, or at least one granule of an extraction or index run failed (run it again to retry the failed granules) |
| 2 | the arguments do not fit together, for example a command without its file or date |
| 3 | `pysgras sample`: the ESA terms were not accepted; `pysgras ref smap --max-gb`: the download would be larger than the limit |
