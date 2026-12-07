"""U.S. Climate Reference Network (USCRN) daily station data from NOAA NCEI. No account needed.

Product ``daily01``: one text file per station and year
(``<base>/<year>/CRND0103-<year>-<ST>_<Location>_<Vector>.txt``), 28 whitespace-separated columns, missing
values -9999 or -99. Days are local standard time days (``LST_DATE``). Soil moisture is volumetric (m3/m3)
at 5, 10, 20, 50 and 100 cm; many stations have only the upper three depths.
"""

from __future__ import annotations

import io
import logging
import re
from pathlib import Path

import numpy as np
import pandas as pd

from pysgras.filters.spatial import as_bbox, bbox_mask
from pysgras.reference._common import days, http_get, read_tables, source_dir, write_table

__all__ = ["fetch", "read", "stations"]

log = logging.getLogger(__name__)

NAME = "uscrn"
BASE_URL = "https://www.ncei.noaa.gov/pub/data/uscrn/products/daily01"
TABLE = "uscrn_daily.parquet"
# Column order of the daily01 files (NCEI readme, product version CRND0103)
FILE_COLUMNS = [
    "WBANNO", "LST_DATE", "CRX_VN", "LONGITUDE", "LATITUDE", "T_DAILY_MAX", "T_DAILY_MIN", "T_DAILY_MEAN",
    "T_DAILY_AVG", "P_DAILY_CALC", "SOLARAD_DAILY", "SUR_TEMP_DAILY_TYPE", "SUR_TEMP_DAILY_MAX",
    "SUR_TEMP_DAILY_MIN", "SUR_TEMP_DAILY_AVG", "RH_DAILY_MAX", "RH_DAILY_MIN", "RH_DAILY_AVG",
    "SOIL_MOISTURE_5_DAILY", "SOIL_MOISTURE_10_DAILY", "SOIL_MOISTURE_20_DAILY", "SOIL_MOISTURE_50_DAILY",
    "SOIL_MOISTURE_100_DAILY", "SOIL_TEMP_5_DAILY", "SOIL_TEMP_10_DAILY", "SOIL_TEMP_20_DAILY",
    "SOIL_TEMP_50_DAILY", "SOIL_TEMP_100_DAILY",
]
# file column -> table column
VALUES = {
    "SOIL_MOISTURE_5_DAILY": "sm_5cm", "SOIL_MOISTURE_10_DAILY": "sm_10cm",
    "SOIL_MOISTURE_20_DAILY": "sm_20cm", "SOIL_MOISTURE_50_DAILY": "sm_50cm",
    "SOIL_MOISTURE_100_DAILY": "sm_100cm", "SOIL_TEMP_5_DAILY": "soil_temp_5cm",
    "P_DAILY_CALC": "rain_mm", "T_DAILY_MEAN": "t_mean",
}
COLUMNS = ["date", "station", "state", "wban", "lat", "lon", *VALUES.values()]
_FILE_RE = re.compile(r'href="(CRND\d{4}-(\d{4})-([A-Z]{2})_([^"]+?)\.txt)"')


def _get(url: str) -> str:
    return http_get(url).decode("utf-8", errors="replace")


def list_files(year: int, states=None, base_url: str = BASE_URL) -> list[str]:
    """Station file names of one year, optionally only of some states (two-letter codes)."""
    keep = {s.upper() for s in states} if states else None
    names = []
    for m in _FILE_RE.finditer(_get(f"{base_url}/{year}/")):
        if keep is None or m.group(3) in keep:
            names.append(m.group(1))
    return sorted(set(names))


def parse_daily(text: str, name: str = "") -> pd.DataFrame:
    """One daily01 station file as a table (``COLUMNS``); missing values become NaN."""
    raw = pd.read_csv(io.StringIO(text), sep=r"\s+", header=None, dtype=str)
    if raw.shape[1] < len(FILE_COLUMNS):
        raise ValueError(f"{name or 'file'}: {raw.shape[1]} columns, expected {len(FILE_COLUMNS)}")
    raw = raw.iloc[:, : len(FILE_COLUMNS)]
    raw.columns = FILE_COLUMNS
    m = re.match(r"CRND\d{4}-\d{4}-([A-Z]{2})_(.+?)\.txt$", Path(name).name) if name else None
    out = pd.DataFrame({
        "date": pd.to_datetime(raw["LST_DATE"], format="%Y%m%d"),
        "station": m.group(2).replace("_", " ") if m else "",
        "state": m.group(1) if m else "",
        "wban": raw["WBANNO"],
        "lat": pd.to_numeric(raw["LATITUDE"], errors="coerce"),
        "lon": pd.to_numeric(raw["LONGITUDE"], errors="coerce"),
    })
    for src, dst in VALUES.items():
        v = pd.to_numeric(raw[src], errors="coerce")
        out[dst] = v.where(v > -99.0)  # -9999 and -99 mark missing values
    return out[COLUMNS]


def fetch(bbox, start, end, out, states=None, base_url: str = BASE_URL, progress=None, **_) -> dict:
    """Daily USCRN data of the stations inside ``bbox``: ``<out>/uscrn/uscrn_daily.parquet``.

    Station positions are in the files, so every station file of the years is read (about 0.1 MB each)
    and the stations outside the box are dropped; ``states`` (e.g. ``["OK", "KS"]``) limits the files.
    The table is rebuilt on every call (the files of the current year grow daily).
    """
    bbox = as_bbox(bbox)
    say = progress or (lambda *_: None)
    d = days(start, end)
    counts = {"files": 0, "failed": 0, "stations": 0, "rows": 0}
    frames = []
    for year in range(d[0].year, d[-1].year + 1):
        names = list_files(year, states, base_url)
        counts["files"] += len(names)
        for name in names:
            try:
                df = parse_daily(_get(f"{base_url}/{year}/{name}"), name)
            except Exception as e:
                log.warning("cannot read %s: %s", name, e)
                counts["failed"] += 1
                continue
            if df.empty:
                continue
            inside = bbox_mask(df["lat"].to_numpy(), df["lon"].to_numpy(), bbox)
            df = df[inside & (df["date"] >= d[0]).to_numpy() & (df["date"] <= d[-1]).to_numpy()]
            if len(df):
                frames.append(df)
                say(f"{name}: {len(df)} days, sm_5cm on {int(df['sm_5cm'].notna().sum())}")
    table = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    write_table(table, Path(out) / NAME / TABLE)
    counts["stations"] = int(table["wban"].nunique())
    counts["rows"] = len(table)
    counts["sm_5cm_days"] = int(table["sm_5cm"].notna().sum()) if len(table) else 0
    return counts


def read(path, start=None, end=None) -> pd.DataFrame:
    """Table written by ``fetch`` (folder ``<out>`` or ``<out>/uscrn``, or the Parquet file)."""
    return read_tables(source_dir(path, NAME), TABLE, start, end)


def stations(df: pd.DataFrame) -> pd.DataFrame:
    """One row per station: position, number of days and days with 5 cm soil moisture."""
    g = df.groupby(["station", "state", "wban"], observed=True)
    out = g.agg(lat=("lat", "first"), lon=("lon", "first"), days=("date", "size"),
                sm_5cm_days=("sm_5cm", "count"), rain_mm=("rain_mm", "sum")).reset_index()
    out["sm_5cm_pct"] = np.round(100.0 * out["sm_5cm_days"] / out["days"], 1)
    return out
