"""SMAP Level 3 radiometer soil moisture (NSIDC DAAC, NASA Earthdata Cloud).

Products: ``SPL3SMP_E`` (enhanced, EASE-Grid 2.0 9 km) and ``SPL3SMP`` (EASE-Grid 2.0 36 km). Both have one
HDF5 file per UTC day with the groups ``Soil_Moisture_Retrieval_Data_AM`` (descending, 6 a.m. local time)
and ``..._PM`` (ascending, 6 p.m.; data sets with the suffix ``_pm``). The files are global, so ``fetch``
downloads a file, keeps the window of the bounding box and deletes the file again.

Search and download use ``earthaccess`` (``pip install "pysgras[reference]"``) and an Earthdata Login
account: ``[earthdata] user`` and ``password`` in ``pysgras.toml``, or the variables ``EARTHDATA_USERNAME``
and ``EARTHDATA_PASSWORD`` (or ``EARTHDATA_TOKEN``), or a ``.netrc`` entry.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from pysgras.filters.spatial import as_bbox
from pysgras.grid.ease2 import get_grid
from pysgras.reference._common import days, read_tables, source_dir, write_table

__all__ = ["download", "fetch", "login", "PRODUCTS", "read", "read_file", "search", "TooLarge"]

log = logging.getLogger(__name__)

NAME = "smap"
# product -> grid and the version used when none is given (checked 2026-12-01)
PRODUCTS = {
    "SPL3SMP_E": {"grid": "ease2-9km", "version": "006"},
    "SPL3SMP": {"grid": "ease2-36km", "version": "009"},
}
PASSES = {
    "AM": ("Soil_Moisture_Retrieval_Data_AM", ""),
    "PM": ("Soil_Moisture_Retrieval_Data_PM", "_pm"),
}
J2000_UTC = pd.Timestamp("2000-01-01T11:58:55.816Z")  # epoch of tb_time_seconds
_NAME_RE = re.compile(r"SMAP_L3_SM_P(?P<e>_E)?_(?P<date>\d{8})_(?P<crid>[A-Z]\d+)_(?P<n>\d{3})")
COLUMNS = ["date", "time", "lat", "lon", "ease_row", "ease_col", "sm", "qual_flag", "recommended",
           "overpass", "product", "crid"]


class TooLarge(RuntimeError):
    """The files to download exceed ``max_gb``."""

    def __init__(self, product: str, n_files: int, gb: float, max_gb: float):
        super().__init__(f"{product}: {n_files} files, {gb:.1f} GB to download, above the limit of "
                         f"{max_gb:g} GB")
        self.product, self.n_files, self.gb, self.max_gb = product, n_files, gb, max_gb


def parse_name(name: str) -> dict:
    """Product, day and composite release id (CRID) from a SMAP L3 file name."""
    m = _NAME_RE.search(Path(name).name)
    if not m:
        return {}
    return {"product": "SPL3SMP_E" if m["e"] else "SPL3SMP", "date": pd.Timestamp(m["date"]),
            "crid": m["crid"], "counter": int(m["n"])}


def _product_of_shape(shape) -> str:
    for prod, info in PRODUCTS.items():
        g = get_grid(info["grid"])
        if tuple(shape) == (g.nrows, g.ncols):
            return prod
    raise ValueError(f"grid shape {tuple(shape)} is not the SMAP 9 km or 36 km global grid")


def read_file(path, bbox=None, passes=("AM",), date=None) -> pd.DataFrame:
    """Cells with soil moisture of one SMAP L3 file, optionally only the grid window of ``bbox``.

    One row per cell and overpass: ``date`` (UTC day of the file), ``time`` (observation time, UTC),
    cell centre ``lat``/``lon``, ``ease_row``/``ease_col`` (0-based, grid of the product), ``sm``
    (m3/m3), ``qual_flag`` (retrieval_qual_flag) and ``recommended`` (bit 0 clear = recommended quality).
    The window is the smallest row/column range that covers the box, so cells just outside the box
    can be included.
    """
    bbox = as_bbox(bbox)
    import h5py

    info = parse_name(str(path))
    day = pd.Timestamp(date).normalize() if date is not None else info.get("date", pd.NaT)
    frames = []
    with h5py.File(path, "r") as f:
        for p in passes:
            group, sfx = PASSES[p.upper()]
            if group not in f:
                continue
            g = f[group]
            sm_ds = g[f"soil_moisture{sfx}"]
            product = _product_of_shape(sm_ds.shape)
            grid = get_grid(PRODUCTS[product]["grid"])
            r0, r1, c0, c1 = grid.window(bbox) if bbox is not None else (0, grid.nrows - 1, 0, grid.ncols - 1)
            win = (slice(r0, r1 + 1), slice(c0, c1 + 1))
            sm = np.array(sm_ds[win], dtype="float64")
            fill = float(np.ravel(sm_ds.attrs.get("_FillValue", -9999.0))[0])
            ok = np.isfinite(sm) & (sm != fill) & (sm >= 0.0)
            rr, cc = np.nonzero(ok)
            row, col = rr + r0, cc + c0
            lon, lat = grid.cell_center(row * grid.ncols + col)
            flag = np.array(g[f"retrieval_qual_flag{sfx}"][win])[ok].astype("int64")
            tname = f"tb_time_seconds{sfx}"
            if tname in g:
                sec = np.array(g[tname][win], dtype="float64")[ok]
                sec = np.where(sec > 0, sec, np.nan)
                time = J2000_UTC + pd.to_timedelta(sec, unit="s")
            else:
                time = pd.DatetimeIndex([pd.NaT] * len(row), tz="UTC")
            frames.append(pd.DataFrame({
                "date": day, "time": time, "lat": lat, "lon": lon,
                "ease_row": row.astype("int32"), "ease_col": col.astype("int32"),
                "sm": sm[ok], "qual_flag": flag, "recommended": (flag & 1) == 0,
                "overpass": p.upper(), "product": product, "crid": info.get("crid", ""),
            }))
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat(frames, ignore_index=True)[COLUMNS]


# ------------------------------------------------------------------ access --
def login(settings=None):
    """Earthdata Login without a prompt: ``pysgras.toml`` values, then environment, then ``.netrc``."""
    try:
        import earthaccess
    except ImportError as e:  # pragma: no cover
        raise ImportError('SMAP access needs earthaccess: pip install "pysgras[reference]"') from e
    if settings is not None and settings.earthdata_user and settings.earthdata_password:
        os.environ["EARTHDATA_USERNAME"] = settings.earthdata_user
        os.environ["EARTHDATA_PASSWORD"] = settings.earthdata_password
    reasons = []
    for strategy in ("environment", "netrc"):
        try:
            auth = earthaccess.login(strategy=strategy)
        except Exception as e:  # each strategy raises its own error (no credentials, rejected login)
            reasons.append(f"{strategy}: {type(e).__name__}")
            continue
        if getattr(auth, "authenticated", False):
            return auth
        reasons.append(f"{strategy}: not authenticated")
    raise RuntimeError("no working Earthdata Login: set [earthdata] user and password in pysgras.toml "
                       "(or EARTHDATA_USERNAME and EARTHDATA_PASSWORD, or a .netrc entry); "
                       + "; ".join(reasons))


def _collection_version(granule) -> str:
    try:
        return str(granule["umm"]["CollectionReference"].get("Version", ""))
    except (KeyError, TypeError, AttributeError):
        return ""


def search(product: str, start, end, version: str | None = None, settings=None) -> list[dict]:
    """Files on the server, one per day (the newest when a day has several): date, name, size_mb, granule."""
    import earthaccess

    login(settings)
    d = days(start, end)
    span = (f"{d[0]:%Y-%m-%d} 00:00:00", f"{d[-1]:%Y-%m-%d} 23:59:59")
    found = list(earthaccess.search_data(short_name=product, version=version or PRODUCTS[product]["version"],
                                         temporal=span))
    if not found and version is None:
        # the built-in version may have been replaced: take the newest version that has files
        found = list(earthaccess.search_data(short_name=product, temporal=span))
        newest = max((_collection_version(g) for g in found), default="")
        found = [g for g in found if _collection_version(g) == newest]
        if found:
            log.warning("%s version %s has no files in the period; using version %s", product,
                        PRODUCTS[product]["version"], newest or "unknown")
    by_day: dict[pd.Timestamp, dict] = {}
    for g in found:
        links = [u for u in g.data_links() if u.lower().endswith(".h5")]
        if not links:
            continue
        name = links[0].rsplit("/", 1)[-1]
        info = parse_name(name)
        if not info or info["date"] < d[0] or info["date"] > d[-1]:
            continue
        size = g.size
        size = float(size() if callable(size) else size)
        item = {"date": info["date"], "name": name, "size_mb": size, "granule": g}
        old = by_day.get(info["date"])
        if old is None or name > old["name"]:
            by_day[info["date"]] = item
    return [by_day[k] for k in sorted(by_day)]


def download(items: list[dict], raw_dir, threads: int = 4) -> list[Path]:
    """Download the files of ``search`` items into ``raw_dir``; returns the HDF5 paths."""
    import earthaccess

    Path(raw_dir).mkdir(parents=True, exist_ok=True)
    paths = earthaccess.download([i["granule"] for i in items], str(raw_dir), threads=threads)
    return [Path(p) for p in paths if str(p).lower().endswith(".h5")]


def day_file(out_dir, product: str, day) -> Path:
    return Path(out_dir) / f"smap_{product}_{pd.Timestamp(day):%Y%m%d}.parquet"


def missing_file(out_dir, product: str, day) -> Path:
    """Marker of a day that had no file on the server (so later runs need no search)."""
    return Path(out_dir) / f"smap_{product}_{pd.Timestamp(day):%Y%m%d}.missing"


def fetch(bbox, start, end, out, *, product: str = "SPL3SMP_E", version: str | None = None,
          passes=("AM",), max_gb: float | None = None, size_only: bool = False, keep_raw: bool = False,
          force: bool = False, threads: int = 4, settings=None, progress=None) -> dict:
    """SMAP L3 soil moisture of a box and period: one small Parquet file per day in ``<out>/smap/``.

    Days already written are skipped, and so are days that had no file on the server at an earlier
    run (marker files ``*.missing``); ``force`` repeats both. When nothing is left to do, no login and
    no search are made. The global files go to
    ``<out>/smap/raw/`` and are deleted after the cut unless ``keep_raw``. ``max_gb`` stops with
    ``TooLarge`` before any download when the files to fetch are larger; ``size_only`` reports the
    size and downloads nothing.
    """
    bbox = as_bbox(bbox)
    product = product.upper()
    if product not in PRODUCTS:
        raise ValueError(f"unknown SMAP product {product!r}; choose from {', '.join(PRODUCTS)}")
    say = progress or (lambda *_: None)
    out_dir = Path(out) / NAME
    raw_dir = out_dir / "raw"
    wanted = days(start, end)
    counts = {"product": product, "version": version or PRODUCTS[product]["version"], "days": len(wanted),
              "done": 0, "skipped": 0, "missing": 0, "failed": 0, "rows": 0, "downloaded_mb": 0.0}
    known_missing = [] if force else [d for d in wanted if missing_file(out_dir, product, d).is_file()]
    todo_days = [d for d in wanted if d not in set(known_missing)
                 and (force or not day_file(out_dir, product, d).is_file())]
    counts["missing"] = len(known_missing)
    counts["skipped"] = len(wanted) - len(todo_days) - len(known_missing)
    if not todo_days:
        counts["to_download_gb"] = 0.0
        return counts
    items = [i for i in search(product, start, end, version, settings) if i["date"] in set(todo_days)]
    not_found = sorted(set(todo_days) - {i["date"] for i in items})
    counts["missing"] += len(not_found)
    gb = sum(i["size_mb"] for i in items) / 1024.0
    counts["to_download_gb"] = round(gb, 2)
    say(f"{product} v{counts['version']}: {len(items)} files to download, {gb:.1f} GB "
        f"({counts['skipped']} days already done, {counts['missing']} not on the server)")
    if size_only:
        return counts
    if max_gb is not None and gb > max_gb:
        raise TooLarge(product, len(items), gb, max_gb)
    out_dir.mkdir(parents=True, exist_ok=True)
    for d in not_found:
        missing_file(out_dir, product, d).write_text("no file on the server\n", encoding="utf-8")
    step = max(1, int(threads))
    for k in range(0, len(items), step):
        batch = items[k:k + step]
        try:
            paths = {Path(p).name: Path(p) for p in download(batch, raw_dir, threads=step)}
        except Exception as e:
            log.warning("download failed for %s..%s: %s", batch[0]["name"], batch[-1]["name"], e)
            counts["failed"] += len(batch)
            continue
        for item in batch:
            p = paths.get(item["name"])
            if p is None or not p.is_file():
                counts["failed"] += 1
                continue
            try:
                df = read_file(p, bbox=bbox, passes=passes, date=item["date"])
                write_table(df, day_file(out_dir, product, item["date"]))
            except Exception as e:
                log.warning("cannot read %s: %s", p.name, e)
                counts["failed"] += 1
                continue
            counts["done"] += 1
            counts["rows"] += len(df)
            counts["downloaded_mb"] += item["size_mb"]
            say(f"{item['date']:%Y-%m-%d} {item['name']} {item['size_mb']:.0f} MB -> {len(df)} cells")
            if not keep_raw:
                p.unlink(missing_ok=True)
    if not keep_raw and raw_dir.is_dir() and not any(raw_dir.iterdir()):
        shutil.rmtree(raw_dir, ignore_errors=True)
    counts["downloaded_mb"] = round(counts["downloaded_mb"], 1)
    return counts


def read(path, product: str | None = None, start=None, end=None, recommended: bool = False) -> pd.DataFrame:
    """Table written by ``fetch`` (folder ``<out>`` or ``<out>/smap``, or one day file).

    ``product`` selects one product when the folder holds both; ``recommended`` keeps only the
    retrievals of recommended quality.
    """
    pattern = f"smap_{product.upper()}_[0-9]*.parquet" if product else "smap_*.parquet"
    df = read_tables(source_dir(path, NAME), pattern, start, end)
    if recommended:
        df = df[df["recommended"]].reset_index(drop=True)
    return df
