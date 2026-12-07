"""Per-granule track index: where and when each reflection track of a granule lies.

Reading a HydroGNSS L1 merged file in place costs about 0.24 s per remote request, and the
reader probes every track (latitude, then longitude) before it reads any data: about 130 s per
granule, whatever the AOI. The index stores, per track group, the number of epochs, latitude
range, longitude range (circular interval), time span and transmitter ids. With it, later queries
skip tracks outside the AOI without touching the file.

Each track also keeps a decimated path (every PATH_STEP-th valid epoch, i.e. every 10 s). A track
is a candidate for a box only if a path segment meets the box widened by PATH_EPS_DEG, which is much
tighter than the latitude/longitude ranges alone (long tracks span tens of degrees). The largest
vertex steps (``path_dlat``, ``path_dlon``) are stored for reference.

The index grows as a by-product of normal reads (only what was read is stored) and can be built
completely with ``pysgras index``. One Parquet file per granule:
``<index_dir>/<sat_id>/<yyyy-mm>/<granule_id>.parquet``; the source file size and processor
version are kept in the Parquet metadata, and a size mismatch (reprocessed file) invalidates it.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from pysgras.filters.spatial import as_bbox

__all__ = ["is_complete", "latest_day", "load", "query", "summary"]

META_KEY = b"pysgras.track_index"
FORMAT = 2            # 2: decimated track path added
PATH_STEP = 10        # keep every 10th valid epoch (1 Hz data: 10 s, about 65 km along track)
COLUMNS = ("group", "track_id", "n", "n_valid", "lat_min", "lat_max", "lon_lo", "lon_hi",
           "t_start", "t_end", "prn", "svn", "gnss_system", "path_dlat", "path_dlon",
           "path_lat", "path_lon")
_INT = ("track_id", "n", "n_valid", "prn", "svn")
_FLOAT = ("lat_min", "lat_max", "lon_lo", "lon_hi", "path_dlat", "path_dlon")


# ------------------------------------------------------------- geometry --
def lon_interval(lon) -> tuple[float, float]:
    """Smallest circular interval (lo, hi) in [-180, 180) holding all finite longitudes.

    lo > hi means the interval wraps across the antimeridian. (nan, nan) if no finite values.
    """
    a = np.asarray(lon, dtype="float64")
    a = a[np.isfinite(a)]
    if a.size == 0:
        return (np.nan, np.nan)
    a = np.sort(((a + 180.0) % 360.0) - 180.0)
    gaps = np.diff(np.concatenate([a, [a[0] + 360.0]]))
    k = int(np.argmax(gaps))          # largest empty gap is between a[k] and a[k+1]
    lo = a[(k + 1) % a.size]
    hi = a[k]
    return (float(lo), float(hi))


def track_path(lat, lon, step: int = PATH_STEP) -> dict:
    """Decimated path of a track (valid epochs only, first and last kept) and its largest steps."""
    lat = np.asarray(lat, dtype="float64")
    lon = np.asarray(lon, dtype="float64")
    v = np.nonzero(np.isfinite(lat) & np.isfinite(lon))[0]
    if v.size == 0:
        return {}
    keep = v[::step]
    if keep[-1] != v[-1]:
        keep = np.append(keep, v[-1])
    plat = lat[keep]
    plon = ((lon[keep] + 180.0) % 360.0) - 180.0
    dlat = float(np.abs(np.diff(plat)).max()) if plat.size > 1 else 0.0
    dlon = float(np.abs(((np.diff(plon) + 180.0) % 360.0) - 180.0).max()) if plon.size > 1 else 0.0
    return {"path_lat": plat.astype("float32"), "path_lon": plon.astype("float32"),
            "path_dlat": dlat, "path_dlon": dlon}


PATH_EPS_DEG = 0.1    # margin for the track curvature between path vertices and float32 rounding


def _path_hits(entry: dict, bbox) -> bool:
    """True if the path polyline (vertex to vertex) meets ``bbox`` expanded by PATH_EPS_DEG.

    Segment against box (Liang-Barsky); longitudes are unwrapped per segment and the box is tested
    at -360, 0 and +360 deg, so tracks and boxes across the antimeridian are handled.
    """
    plat = np.asarray(entry["path_lat"], dtype="float64")
    plon = np.asarray(entry["path_lon"], dtype="float64")
    if plat.size == 0:
        return True
    y0, y1 = bbox[1] - PATH_EPS_DEG, bbox[3] + PATH_EPS_DEG
    if plat.max() < y0 or plat.min() > y1:
        return False
    coslat = max(np.cos(np.radians(min(max(abs(bbox[1]), abs(bbox[3])), 89.0))), 0.1)
    ex = PATH_EPS_DEG / coslat
    x0 = bbox[0] - ex
    x1 = (bbox[2] if bbox[0] <= bbox[2] else bbox[2] + 360.0) + ex
    if x1 - x0 >= 360.0:
        return True
    if plat.size == 1:
        ax, ay, dx, dy = plon, plat, np.zeros(1), np.zeros(1)
    else:
        ax, ay = plon[:-1], plat[:-1]
        dx = ((np.diff(plon) + 180.0) % 360.0) - 180.0      # shortest way round
        dy = np.diff(plat)
    for shift in (-360.0, 0.0, 360.0):
        xa = ax - shift
        t0 = np.zeros(ax.size)
        t1 = np.ones(ax.size)
        ok = np.ones(ax.size, dtype=bool)
        for p, q in ((-dx, xa - x0), (dx, x1 - xa), (-dy, ay - y0), (dy, y1 - ay)):
            zero = p == 0
            ok &= ~(zero & (q < 0))
            with np.errstate(divide="ignore", invalid="ignore"):
                r = q / p
            t0 = np.where(~zero & (p < 0), np.maximum(t0, r), t0)
            t1 = np.where(~zero & (p > 0), np.minimum(t1, r), t1)
        if (ok & (t0 <= t1)).any():
            return True
    return False


def _segments(lo: float, hi: float) -> list[tuple[float, float]]:
    if lo <= hi:
        return [(lo, hi)]
    return [(lo, 180.0), (-180.0, hi)]


def lon_overlap(a_lo: float, a_hi: float, b_lo: float, b_hi: float) -> bool:
    """True if two circular longitude intervals overlap (lo > hi wraps)."""
    return any(x0 <= y1 and y0 <= x1 for x0, x1 in _segments(a_lo, a_hi) for y0, y1 in _segments(b_lo, b_hi))


def may_hit(entry: dict, bbox) -> bool:
    """False only if the indexed track certainly has no point in ``bbox`` (lon0, lat0, lon1, lat1)."""
    if bbox is None or entry is None:
        return True
    if entry.get("n_valid", entry.get("n", 1)) == 0:
        return False
    la0, la1 = entry.get("lat_min"), entry.get("lat_max")
    if la0 is not None and np.isfinite(la0):
        if la1 < bbox[1] or la0 > bbox[3]:
            return False
    lo, hi = entry.get("lon_lo"), entry.get("lon_hi")
    if lo is not None and np.isfinite(lo):
        if not lon_overlap(lo, hi, bbox[0], bbox[2]):
            return False
    path = entry.get("path_lat")
    if path is not None and len(path) > 0:
        return _path_hits(entry, bbox)
    return True


# ------------------------------------------------------------------ I/O --
def index_path(index_dir: str | Path, granule) -> Path:
    return Path(index_dir) / granule.sat_id / f"{granule.day:%Y-%m}" / f"{granule.id}.parquet"


def load(path: str | Path, file_size: int | None = None) -> tuple[dict, dict] | None:
    """(entries by group, file metadata) or None if absent or stale (size mismatch)."""
    path = Path(path)
    if not path.is_file():
        return None
    table = pq.read_table(path)
    meta = json.loads((table.schema.metadata or {}).get(META_KEY, b"{}").decode("utf-8"))
    if file_size and meta.get("file_size") and int(meta["file_size"]) != int(file_size):
        return None
    df = table.to_pandas()
    entries = {}
    for rec in df.to_dict("records"):
        e = {}
        for k, v in rec.items():
            if isinstance(v, (list, np.ndarray)):
                if len(v):
                    e[k] = np.asarray(v, dtype="float32")
            elif v is None or v is pd.NA or (np.isscalar(v) and pd.isna(v)):
                continue
            else:
                e[k] = int(v) if k in _INT else v
        entries[str(rec["group"])] = e
    return entries, meta


def save(path: str | Path, entries: dict, meta: dict) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for g, e in sorted(entries.items()):
        r = {c: e.get(c) for c in COLUMNS}
        r["group"] = g
        rows.append(r)
    df = pd.DataFrame(rows, columns=list(COLUMNS))
    for c in _INT:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    for c in _FLOAT:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    for c in ("t_start", "t_end"):
        df[c] = pd.to_datetime(df[c], utc=True)
    df["gnss_system"] = df["gnss_system"].astype("string")
    for c in ("path_lat", "path_lon"):
        df[c] = [[] if v is None else np.asarray(v, dtype="float32").tolist() for v in df[c]]
    table = pa.Table.from_pandas(df, preserve_index=False)
    for c in ("path_lat", "path_lon"):
        table = table.set_column(table.schema.get_field_index(c), c,
                                 table[c].cast(pa.list_(pa.float32())))
    md = dict(table.schema.metadata or {})
    md[META_KEY] = json.dumps({**meta, "format": FORMAT}, default=str).encode("utf-8")
    table = table.replace_schema_metadata(md)
    tmp = path.with_name(f".{path.name}.tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(path)
    return path


def is_complete(entries: dict, meta: dict) -> bool:
    """Complete index of the current format (older formats are rebuilt by ``pysgras index``)."""
    return bool(meta.get("complete")) and bool(entries) and int(meta.get("format", 1)) >= FORMAT


def query(index_dir: str | Path, bbox=None, start=None, end=None, sat_id=None) -> pd.DataFrame:
    """Tracks of all indexed granules that may cross ``bbox`` within [start, end) (UTC).

    Uses only the index files; tracks without longitude or time information are kept
    (conservative). Returns one row per track with the granule id and file path.
    """
    bbox = as_bbox(bbox)
    files = sorted(Path(index_dir).glob("*/*/*.parquet"))
    if sat_id:
        files = [f for f in files if f.parent.parent.name == sat_id]
    out = []
    t0 = pd.Timestamp(start, tz="UTC") if start is not None else None
    t1 = pd.Timestamp(end, tz="UTC") if end is not None else None
    for f in files:
        got = load(f)
        if got is None:
            continue
        entries, meta = got
        for g, e in entries.items():
            if not may_hit(e, bbox):
                continue
            ts, te = e.get("t_start"), e.get("t_end")
            if t0 is not None and te is not None and pd.Timestamp(te) < t0:
                continue
            if t1 is not None and ts is not None and pd.Timestamp(ts) >= t1:
                continue
            out.append({"granule_id": meta.get("granule_id", f.stem), **e, "group": g,
                        "complete": bool(meta.get("complete"))})
    return pd.DataFrame(out)


def _granule_day(stem: str):
    """Centre day of a granule id like HG1_L1_20260801_H06 (None if not parseable)."""
    parts = stem.split("_")
    try:
        return pd.Timestamp(parts[2]).date()
    except (IndexError, ValueError):
        return None


def latest_day(index_dir: str | Path, sat_id: str):
    """Centre day of the newest indexed granule of one satellite (None if none)."""
    days = [_granule_day(f.stem) for f in Path(index_dir).glob(f"{sat_id}/*/*.parquet")]
    days = [d for d in days if d is not None]
    return max(days) if days else None


def summary(index_dir: str | Path) -> pd.DataFrame:
    """Granules, tracks, complete indexes and processor versions per satellite and month."""
    rows = []
    for f in sorted(Path(index_dir).glob("*/*/*.parquet")):
        got = load(f)
        if got is None:
            continue
        entries, meta = got
        rows.append({"sat": f.parent.parent.name, "month": f.parent.name, "granule": f.stem,
                     "tracks": len(entries), "complete": is_complete(entries, meta),
                     "version": str(meta.get("L1Merge_ProcessorVersion", ""))})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return (df.groupby(["sat", "month"])
              .agg(granules=("granule", "size"), tracks=("tracks", "sum"),
                   complete=("complete", "sum"),
                   versions=("version", lambda v: ", ".join(sorted(set(v)))),
                   first=("granule", "min"), last=("granule", "max"))
              .reset_index())

