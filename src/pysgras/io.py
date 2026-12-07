"""Storage of canonical specular-point tables as hive-partitioned Parquet.

Layout: ``<root>/mission=<m>/sat_id=<s>/year=<YYYY>/month=<MM>/<name>.parquet``.
One file per source granule keeps writes idempotent (re-processing a granule
overwrites its own file only).
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from pysgras.schema import COLUMN_NAMES, SCHEMA_VERSION, conform

__all__ = ["read_granule_attrs", "read_points", "read_schema_version", "read_table", "write_points",
           "write_table"]

GRANULE_ATTRS_KEY = b"pysgras.granule_attrs"
SCHEMA_VERSION_KEY = b"pysgras.schema_version"
PACKAGE_VERSION_KEY = b"pysgras.version"


def _stamp(table: pa.Table, metadata: dict | None = None) -> pa.Table:
    """Table with the format version, the package version and optional granule attributes."""
    from pysgras import __version__

    meta = dict(table.schema.metadata or {})
    meta[SCHEMA_VERSION_KEY] = SCHEMA_VERSION.encode("utf-8")
    meta[PACKAGE_VERSION_KEY] = __version__.encode("utf-8")
    if metadata:
        meta[GRANULE_ATTRS_KEY] = json.dumps(metadata, default=str).encode("utf-8")
    return table.replace_schema_metadata(meta)


def write_table(df: pd.DataFrame, path: str | Path, compression: str = "zstd",
                metadata: dict | None = None) -> Path:
    """Write a table to one Parquet file and return its path.

    The file carries the version of the stored format (``SCHEMA_VERSION``) and of the package in its
    Parquet metadata, see ``read_schema_version``; ``metadata`` is stored as with ``write_points``.
    It is written under a hidden temporary name first, so readers never see a partial file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    table = _stamp(pa.Table.from_pandas(df, preserve_index=False), metadata)
    tmp = path.with_name(f".{path.name}.tmp")
    pq.write_table(table, tmp, compression=compression)
    tmp.replace(path)
    return path


def _first_file(path: str | Path) -> Path | None:
    path = Path(path)
    if path.is_file():
        return path
    for f in sorted(path.rglob("*.parquet")):
        if not f.name.startswith("."):
            return f
    return None


def read_schema_version(path: str | Path) -> str | None:
    """Version of the stored format of a Parquet file, or of the first file of a table folder.

    None for a file written before the version was stored (PySGRAS 0.4 and older) and for a folder
    without Parquet files.
    """
    f = _first_file(path)
    if f is None:
        return None
    raw = (pq.read_schema(str(f)).metadata or {}).get(SCHEMA_VERSION_KEY)
    return raw.decode("utf-8") if raw else None


def _check_version(path: str | Path) -> None:
    """Warn when the table was written in a newer format than this package knows."""
    try:
        version = read_schema_version(path)
        newer = version is not None and int(version.split(".")[0]) > int(SCHEMA_VERSION.split(".")[0])
    except (OSError, ValueError):
        return
    if newer:
        warnings.warn(f"{path}: stored format {version} is newer than this PySGRAS reads ({SCHEMA_VERSION}); "
                      "update the package", stacklevel=3)


def partition_dir(root: str | Path, mission: str, sat_id: str, year: int, month: int) -> Path:
    return Path(root) / f"mission={mission}" / f"sat_id={sat_id}" / f"year={year:04d}" / (
        f"month={month:02d}"
    )


def write_points(
    df: pd.DataFrame,
    root: str | Path,
    name: str,
    mission: str,
    sat_id: str,
    year: int,
    month: int,
    *,
    compression: str = "zstd",
    metadata: dict | None = None,
    canonical: bool = True,
) -> Path:
    """Write one table (typically one granule) to its partition. Returns the file path.

    ``metadata`` (e.g. the reader's ``granule_attrs``: processor versions, flag thresholds)
    is stored as JSON in the Parquet schema metadata, see ``read_granule_attrs``. The version of the
    stored format and of the package are always stored, see ``read_schema_version``.
    ``canonical=False`` writes the table as it is (e.g. the 25 Hz coherent-channel table).
    """
    out_dir = partition_dir(root, mission, sat_id, year, month)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.parquet"
    out = (conform(df) if canonical else df).drop(columns=["mission", "sat_id"], errors="ignore")
    # Store categoricals as plain strings: Parquet dictionary-encodes them anyway and
    # string columns keep dataset filters simple across pyarrow versions.
    for c in out.columns:
        if isinstance(out[c].dtype, pd.CategoricalDtype):
            out[c] = out[c].astype("string")
    table = _stamp(pa.Table.from_pandas(out, preserve_index=False), metadata)
    # hidden temp name: dataset readers ignore files starting with "." during concurrent writes
    tmp = path.with_name(f".{path.name}.tmp")
    pq.write_table(table, tmp, compression=compression)
    tmp.replace(path)
    return path


def read_granule_attrs(path: str | Path) -> dict:
    """Granule attributes stored by ``write_points`` (empty dict for older files)."""
    meta = pq.read_schema(str(path)).metadata or {}
    raw = meta.get(GRANULE_ATTRS_KEY)
    return json.loads(raw.decode("utf-8")) if raw else {}


def read_table(root: str | Path, columns: list[str] | None = None) -> pd.DataFrame:
    """Read a Parquet table (folder or file) written by PySGRAS, with the columns of all its files.

    A table folder can hold files of several processor versions with different columns (L2 SSM 3.7 has
    two columns more than 3.6). ``pandas.read_parquet`` and a plain pyarrow dataset take the columns of
    the first file and drop the others without a message. Here the schemas of all files are merged and
    the gaps are filled with missing values. The partition columns (``mission``, ``sat_id``, ``year``,
    ``month``) are included.
    """
    root = Path(root)
    _check_version(root)
    if root.is_file():
        return pd.read_parquet(root, columns=columns)
    base = ds.dataset(str(root), format="parquet", partitioning="hive")
    seen: dict[tuple, pa.Schema] = {}
    for f in base.files:
        s = pq.read_schema(f).remove_metadata()
        seen.setdefault(tuple((fld.name, str(fld.type)) for fld in s), s)
    if len(seen) > 1:
        schemas = [base.schema.remove_metadata(), *seen.values()]
        try:
            schema = pa.unify_schemas(schemas, promote_options="permissive")
        except TypeError:  # pyarrow without promote_options
            schema = pa.unify_schemas(schemas)
        base = ds.dataset(str(root), format="parquet", partitioning="hive", schema=schema)
    table = base.to_table(columns=columns)
    df = table.to_pandas()
    for fld in table.schema:  # flags with gaps: nullable boolean instead of object
        if pa.types.is_boolean(fld.type) and df[fld.name].dtype == object:
            df[fld.name] = df[fld.name].astype("boolean")
    return df


def read_points(
    root: str | Path,
    *,
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
    columns: list[str] | None = None,
    mission: str | None = None,
    sat_id: str | list[str] | None = None,
    signal: str | None = None,
    pol: str | None = None,
) -> pd.DataFrame:
    """Read a canonical table with partition and row filters pushed down to Parquet."""
    _check_version(root)
    dataset = ds.dataset(str(root), format="parquet", partitioning="hive")
    expr = None

    def _and(e):
        nonlocal expr
        expr = e if expr is None else expr & e

    if mission:
        _and(ds.field("mission") == mission)
    if sat_id:
        ids = [sat_id] if isinstance(sat_id, str) else list(sat_id)
        _and(ds.field("sat_id").isin(ids))
    if start is not None:
        t0 = pd.Timestamp(start, tz="UTC") if pd.Timestamp(start).tzinfo is None else pd.Timestamp(start)
        _and(ds.field("year") >= t0.year)
        _and(ds.field("time") >= pa.scalar(t0.to_pydatetime(), pa.timestamp("ns", tz="UTC")))
    if end is not None:
        t1 = pd.Timestamp(end, tz="UTC") if pd.Timestamp(end).tzinfo is None else pd.Timestamp(end)
        _and(ds.field("year") <= t1.year)
        _and(ds.field("time") < pa.scalar(t1.to_pydatetime(), pa.timestamp("ns", tz="UTC")))
    if signal:
        _and(ds.field("signal") == signal)
    if pol:
        _and(ds.field("pol") == pol)

    cols = None
    if columns is not None:
        cols = sorted(set(columns) | {"time", "mission", "sat_id", "granule_id", "sp_lat", "sp_lon"})
    table = dataset.to_table(columns=cols, filter=expr)
    df = table.to_pandas()
    for part in ("year", "month"):
        if part in df.columns:
            df = df.drop(columns=part)
    ordered = [c for c in COLUMN_NAMES if c in df.columns] + [
        c for c in df.columns if c not in COLUMN_NAMES
    ]
    return conform(df[ordered])
