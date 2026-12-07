"""ERA5-Land daily total precipitation from the Copernicus Climate Data Store (CDS).

ERA5-Land accumulates precipitation from 00 UTC, so the field at 00 UTC holds the total of the previous
UTC day. ``fetch`` therefore requests only the 00 UTC fields of the hourly data set
``reanalysis-era5-land`` for the box (one small NetCDF file per month) and shifts them back one day. The
CDS entry with daily statistics has no accumulated variables.

Access uses ``cdsapi`` (``pip install "pysgras[reference]"``) and a CDS account: ``[cds] key`` in
``pysgras.toml``, or the ``cdsapi`` defaults (``~/.cdsapirc``, ``CDSAPI_URL`` and ``CDSAPI_KEY``). The
licence of ERA5-Land must be accepted once on the data set page of the CDS.
"""

from __future__ import annotations

import logging
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from pysgras.filters.spatial import as_bbox
from pysgras.reference._common import days, read_tables, source_dir, write_table
from pysgras.schema import normalize_lon

__all__ = ["daily_mean", "fetch", "read", "read_raw"]

log = logging.getLogger(__name__)

NAME = "era5land"
DATASET = "reanalysis-era5-land"
TABLE = "era5land_daily.parquet"
COLUMNS = ["date", "lat", "lon", "rain_mm"]


def _client(settings=None):
    try:
        import cdsapi
    except ImportError as e:  # pragma: no cover
        raise ImportError('ERA5-Land access needs cdsapi: pip install "pysgras[reference]"') from e
    try:
        if settings is not None and settings.cds_key:
            return cdsapi.Client(url=settings.cds_url, key=settings.cds_key)
        return cdsapi.Client()
    except Exception as e:
        raise RuntimeError("no CDS API key: set [cds] key in pysgras.toml (or use ~/.cdsapirc); "
                           f"cdsapi said: {e}") from e


def requests_for(bbox, start, end, variable: str = "total_precipitation") -> list[tuple[str, dict]]:
    """CDS requests (one per month) for the 00 UTC fields that hold the daily totals of the period."""
    bbox = as_bbox(bbox)
    lon_min, lat_min, lon_max, lat_max = (float(x) for x in bbox)
    stamps = days(start, end) + pd.Timedelta(days=1)  # total of day D is the field at 00 UTC of D + 1
    out = []
    for (year, month), grp in pd.Series(stamps, index=stamps).groupby([stamps.year, stamps.month]):
        out.append((f"{year:04d}{month:02d}", {
            "variable": [variable],
            "year": f"{year:04d}",
            "month": f"{month:02d}",
            "day": [f"{t.day:02d}" for t in grp],
            "time": ["00:00"],
            "data_format": "netcdf",
            "download_format": "unarchived",
            "area": [lat_max, lon_min, lat_min, lon_max],  # north, west, south, east
        }))
    return out


def _unzip(path: Path) -> Path:
    """The CDS can deliver a zip archive: replace it by the NetCDF file inside."""
    with open(path, "rb") as f:
        if f.read(2) != b"PK":
            return path
    with zipfile.ZipFile(path) as z:
        inner = [n for n in z.namelist() if n.lower().endswith(".nc")]
        data = z.read(inner[0])
    path.write_bytes(data)
    return path


def read_raw(path) -> pd.DataFrame:
    """Daily totals (mm) from one CDS NetCDF file of 00 UTC ``tp`` fields (``COLUMNS``)."""
    import xarray as xr

    with xr.open_dataset(path) as ds:
        da = ds["tp"].load()
    tname = "valid_time" if "valid_time" in da.dims else "time"
    for extra in [d for d in da.dims if d not in (tname, "latitude", "longitude")]:
        da = da.mean(extra, skipna=True)  # e.g. expver: final and preliminary data fill each other
    da = da.transpose(tname, "latitude", "longitude")
    t = pd.DatetimeIndex(da[tname].values)
    lat = np.asarray(da["latitude"].values, dtype="float64")
    lon = normalize_lon(da["longitude"].values)
    tt, la, lo = np.meshgrid(np.arange(len(t)), lat, lon, indexing="ij")
    df = pd.DataFrame({
        "date": (t - pd.Timedelta(days=1)).normalize()[tt.ravel()],
        "lat": la.ravel(), "lon": lo.ravel(),
        "rain_mm": np.clip(np.asarray(da.values, dtype="float64").ravel() * 1000.0, 0.0, None),
    })
    keep = np.asarray(t.hour == 0)[tt.ravel()] & np.isfinite(df["rain_mm"].to_numpy())
    return df[keep].reset_index(drop=True)[COLUMNS]


def fetch(bbox, start, end, out, force: bool = False, settings=None, progress=None, **_) -> dict:
    """Daily rainfall of a box and period: ``<out>/era5land/era5land_daily.parquet``.

    The monthly request files stay in ``<out>/era5land/raw/`` and are reused (``force`` requests them again).
    """
    bbox = as_bbox(bbox)
    say = progress or (lambda *_: None)
    out_dir = Path(out) / NAME
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    counts = {"requests": 0, "reused": 0, "rows": 0}
    client = None
    frames = []
    for key, request in requests_for(bbox, start, end):
        target = raw_dir / f"era5land_tp_{key}.nc"
        days_tag = raw_dir / f"era5land_tp_{key}.days"
        wanted = ",".join(request["day"]) + "|" + ",".join(f"{v:g}" for v in request["area"])
        if force or not target.is_file() or not days_tag.is_file() or days_tag.read_text() != wanted:
            client = client or _client(settings)
            say(f"CDS request {key}: {len(request['day'])} fields")
            client.retrieve(DATASET, request, str(target))
            _unzip(target)
            days_tag.write_text(wanted)
            counts["requests"] += 1
        else:
            counts["reused"] += 1
        frames.append(read_raw(target))
    d = days(start, end)
    table = pd.concat(frames, ignore_index=True)
    table = table[(table["date"] >= d[0]) & (table["date"] <= d[-1])].sort_values(["date", "lat", "lon"])
    write_table(table.reset_index(drop=True), out_dir / TABLE)
    counts["rows"] = len(table)
    counts["days"] = int(table["date"].nunique())
    counts["mean_total_mm"] = round(float(table.groupby(["lat", "lon"])["rain_mm"].sum().mean()), 1)
    return counts


def read(path, start=None, end=None) -> pd.DataFrame:
    """Table written by ``fetch`` (folder ``<out>`` or ``<out>/era5land``, or the Parquet file)."""
    return read_tables(source_dir(path, NAME), TABLE, start, end)


def daily_mean(df: pd.DataFrame) -> pd.DataFrame:
    """Area mean per day (plain mean of the grid points: fine for boxes of a few degrees)."""
    return df.groupby("date", as_index=False)["rain_mm"].mean()
