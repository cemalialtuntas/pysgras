# Reference data

`pysgras.reference` fetches independent data for comparisons with HydroGNSS products. Every source
is cut to the bounding box of the AOI and stored as a small Parquet table, so a study keeps only
what it uses.

| Source | Data | Account | Output in `<out>/<source>/` |
|---|---|---|---|
| `smap` | SMAP L3 radiometer soil moisture: `SPL3SMP_E` (enhanced, EASE-Grid 2.0 9 km) or `SPL3SMP` (36 km), NSIDC DAAC | NASA Earthdata Login | one file per day, `smap_<product>_<yyyymmdd>.parquet` |
| `uscrn` | U.S. Climate Reference Network daily station files: soil moisture at 5 to 100 cm, soil temperature, rainfall (NOAA NCEI) | none | `uscrn_daily.parquet` |
| `era5land` | ERA5-Land daily total precipitation, 0.1 degree (Copernicus Climate Data Store) | CDS API key | `era5land_daily.parquet` |

## Installation and accounts

```bash
pip install "pysgras[reference]"     # adds earthaccess and cdsapi
```

Both accounts are free. Add them to `pysgras.toml` (git-ignored):

```toml
[earthdata]            # https://urs.earthdata.nasa.gov
user = "..."
password = "..."

[cds]                  # https://cds.climate.copernicus.eu, API key from the profile page
key = "..."
```

Without these entries the usual settings of the two libraries are used: `EARTHDATA_USERNAME` and
`EARTHDATA_PASSWORD` or a `.netrc` entry for Earthdata, `~/.cdsapirc` for the CDS. The ERA5-Land
licence must be accepted once on the data set page of the CDS. USCRN needs nothing.

## Commands

```bash
# SMAP: size first, then the download (the global daily files are deleted after the cut)
pysgras ref smap --aoi=-103,33.5,-94.5,40 --start 2026-08-01 --end 2026-10-31 --size-only
pysgras ref smap --aoi=-103,33.5,-94.5,40 --start 2026-08-01 --end 2026-10-31 --max-gb 10
pysgras ref smap --aoi=-103,33.5,-94.5,40 --start 2026-08-01 --end 2026-10-31 --smap-product SPL3SMP

# USCRN stations inside the box (optionally only the files of some states)
pysgras ref uscrn --aoi=-103,33.5,-94.5,40 --start 2026-08-01 --end 2026-10-31 --states OK KS TX

# ERA5-Land daily rainfall
pysgras ref era5land --aoi=-103,33.5,-94.5,40 --start 2026-08-01 --end 2026-10-31
```

- The default output folder is `data/reference` (`--out`).
- SMAP files are global (the 9 km product is much larger than the 36 km product). `--max-gb` stops
  with exit code 3 before any download when the files of the period are larger than the limit;
  `--size-only` only reports the size. Days already written are skipped, so an interrupted run
  continues; days without a file on the server are remembered (`*.missing`) until `--force`. `--passes AM PM` adds the 6 p.m. overpass (default: 6 a.m. only). `--keep-raw` keeps the
  HDF5 files.
- USCRN: station positions are in the files, so the files of the year are read and the stations
  outside the box dropped. The table is rebuilt on every call.
- ERA5-Land: one small request per month; the request files are kept and reused.

## Python

```python
from pysgras import reference
from pysgras.reference import era5land, smap, uscrn

box = (-103.0, 33.5, -94.5, 40.0)
reference.fetch("uscrn", box, "2026-08-01", "2026-10-31", "data/reference")

sm = smap.read("data/reference", recommended=True)   # date, time, lat, lon, ease_row, ease_col, sm, ...
st = uscrn.read("data/reference")                     # date, station, state, lat, lon, sm_5cm, rain_mm, ...
rain = era5land.read("data/reference")                # date, lat, lon, rain_mm
print(uscrn.stations(st))                             # one row per station with data availability
print(era5land.daily_mean(rain))                      # area mean per day
```

## Tables

| Source | Columns | Notes |
|---|---|---|
| `smap` | `date`, `time`, `lat`, `lon`, `ease_row`, `ease_col`, `sm`, `qual_flag`, `recommended`, `overpass`, `product`, `crid` | `date` is the UTC day of the file, `time` the observation time (UTC); `sm` in m3/m3; `lat`/`lon` are cell centres of the product grid; `recommended` is true when bit 0 of `retrieval_qual_flag` is clear; cells without retrieval are not stored |
| `uscrn` | `date`, `station`, `state`, `wban`, `lat`, `lon`, `sm_5cm`, `sm_10cm`, `sm_20cm`, `sm_50cm`, `sm_100cm`, `soil_temp_5cm`, `rain_mm`, `t_mean` | `date` is the local standard time day; soil moisture in m3/m3; missing values are NaN |
| `era5land` | `date`, `lat`, `lon`, `rain_mm` | total of the UTC day in mm (the 00 UTC field of the next day, which holds the accumulation of the day) |

## Adding a source

A source is one module in `pysgras/reference/` with `fetch(bbox, start, end, out, **options)`, which
writes its table under `<out>/<name>/` and returns counts, and `read(path, **options)`, which returns
a table with `date`, `lat`, `lon` and the value columns. Add its name to `reference.SOURCES` and, for
the command line, to the choices of `pysgras ref`.
