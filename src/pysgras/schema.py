"""Canonical specular-point table used by every PySGRAS module.

Each mission reader converts its native product into this table. Downstream
code (filters, gridding, analysis, plotting) only relies on these columns.
Units: angles in degrees, reflectivity / NBRCS / SNR in dB, time in UTC.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

__all__ = ["Column", "COLUMN_NAMES", "COLUMNS", "conform", "describe_schema", "empty_frame", "INT_FILL",
           "normalize_lon", "REQUIRED", "SCHEMA_VERSION"]


@dataclass(frozen=True)
class Column:
    """One column of the canonical point table: name, pandas dtype, unit, description and whether every
    reader must fill it."""

    name: str
    dtype: str
    unit: str
    description: str
    required: bool = False


INT_FILL = -1
"""Missing value of the integer columns."""

# Version of the stored table format, written into every Parquet file (``pysgras.io``).
# The first number changes when a column is removed or changes its type, unit or meaning;
# the second when columns or flag bits are added. Files of an older second number stay readable.
SCHEMA_VERSION = "1.0"
"""Version of the stored table format, written into the Parquet metadata of every table."""

COLUMNS: tuple[Column, ...] = (
    Column("time", "datetime64[ns, UTC]", "", "Specular point epoch (UTC)", True),
    Column("mission", "category", "", "Mission name, e.g. HydroGNSS", True),
    Column("sat_id", "category", "", "Receiver satellite, e.g. HG1, HG2", True),
    Column("granule_id", "category", "", "Source granule identifier", True),
    Column("product_version", "category", "", "Product / processor version"),
    Column("track_id", "int32", "", "Track index inside the granule"),
    Column("channel", "int16", "", "Receiver channel"),
    Column("gnss_system", "category", "", "Transmitter constellation: GPS, Galileo"),
    Column("prn", "int16", "", "Transmitter PRN"),
    Column("signal", "category", "", "Frequency band: L1 (L1/E1), L5 (L5/E5a)"),
    Column("pol", "category", "", "Receive polarization: LHCP, RHCP"),
    Column("sp_lat", "float64", "deg", "Specular point latitude", True),
    Column("sp_lon", "float64", "deg", "Specular point longitude [-180, 180)", True),
    Column("inc_angle", "float32", "deg", "Incidence angle at the specular point"),
    Column("reflectivity", "float32", "dB", "Reflectivity (Gamma) at the specular point"),
    Column("nbrcs", "float32", "dB", "Normalized bistatic radar cross section (sigma0)"),
    Column("snr", "float32", "dB", "Reflected signal SNR"),
    Column("coherence", "float32", "1", "Coherence metric (e.g. CC or power spread ratio)"),
    Column("qflags", "uint64", "", "Quality flag bit mask, see pysgras.missions.<m>.flags"),
)
"""The main columns of the point table with type, unit and description."""

COLUMN_NAMES: tuple[str, ...] = tuple(c.name for c in COLUMNS)
"""Names of ``COLUMNS`` in table order."""
REQUIRED: tuple[str, ...] = tuple(c.name for c in COLUMNS if c.required)
"""Columns that every point table must have."""
_BY_NAME = {c.name: c for c in COLUMNS}


def empty_frame() -> pd.DataFrame:
    """Return an empty canonical table with correct dtypes."""
    return conform(pd.DataFrame({name: [] for name in REQUIRED}))


def normalize_lon(lon) -> np.ndarray:
    """Wrap longitudes to [-180, 180)."""
    lon = np.asarray(lon, dtype="float64")
    return ((lon + 180.0) % 360.0) - 180.0


def conform(df: pd.DataFrame, keep_extra: bool = True) -> pd.DataFrame:
    """Coerce a reader output to the canonical schema.

    Missing optional columns are added (NaN, INT_FILL or 0). Extra columns are kept
    after the canonical ones when ``keep_extra`` is True.
    """
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    n = len(df)
    out = {}
    for col in COLUMNS:
        if col.name in df.columns:
            s = df[col.name]
        elif col.dtype.startswith("float"):
            s = pd.Series(np.full(n, np.nan, dtype=col.dtype), index=df.index)
        elif col.dtype.startswith("int"):
            s = pd.Series(np.full(n, INT_FILL, dtype=col.dtype), index=df.index)
        elif col.dtype.startswith("uint"):
            s = pd.Series(np.zeros(n, dtype=col.dtype), index=df.index)
        else:
            s = pd.Series([None] * n, index=df.index, dtype="object")
        out[col.name] = _cast(s, col)

    result = pd.DataFrame(out, index=df.index)
    result["sp_lon"] = normalize_lon(result["sp_lon"].to_numpy())
    if keep_extra:
        for name in df.columns:
            if name not in _BY_NAME:
                result[name] = df[name]
    return result.reset_index(drop=True)


def _cast(s: pd.Series, col: Column) -> pd.Series:
    if col.dtype.startswith("datetime64"):
        return pd.to_datetime(s, utc=True)
    if col.dtype == "category":
        return s.astype("string").astype("category")
    if col.dtype.startswith(("int", "uint")):
        return pd.to_numeric(s, errors="coerce").fillna(
            0 if col.dtype.startswith("uint") else INT_FILL
        ).astype(col.dtype)
    return pd.to_numeric(s, errors="coerce").astype(col.dtype)


def describe_schema() -> pd.DataFrame:
    """Schema as a table (handy for docs and notebooks)."""
    return pd.DataFrame(
        [(c.name, c.dtype, c.unit, c.required, c.description) for c in COLUMNS],
        columns=["name", "dtype", "unit", "required", "description"],
    )
