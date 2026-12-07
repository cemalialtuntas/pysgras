"""L2 and L3 product extraction: mirror the files, read them locally, write tables or grids.

L2 and L3 files are small (L2 median 4 to 53 MB per granule, L3 3 to 52 MB per file), and opening
one in place over SFTP costs 4 to 29 s because of the many track groups, while a local read takes
about 1 s. So every product job downloads the missing file into the local mirror (resumable, kept
for later runs) and reads it from disk.

Outputs under ``out``:
- L2 and L3 SSM: Parquet tables ``<out>/<table>/mission=HydroGNSS/sat_id=<sat>/year=/month=/<id>.parquet``
  (tables ``l2_ssm``, ``l2_ft``, ``l2_si_low``, ``l2_si_high``, ``l2_fb``, ``l2_sws``, ``l3_ssm``);
- L3 FT and FB: one NetCDF file per day or month, cropped to the AOI, ``<out>/l3_ft/L3-FT_yyyymmdd.nc``.

Rows without retrieval are dropped by default (``keep_empty=False``; see the varmap
``empty_if_all_missing``). A manifest per table makes runs resumable.

L2 granules outside the AOI are skipped without a download when the local L1 track index is
complete for them (see ``outside_aoi``).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from pysgras.access import mirror, trackindex
from pysgras.access.catalog import Granule, L3Item, granules_between, l3_items_between
from pysgras.access.manifest import Manifest
from pysgras.config import Settings, load_settings
from pysgras.filters.spatial import AOI, clip
from pysgras.io import write_points

__all__ = ["get_spec", "items", "PRODUCTS", "ProductSpec", "run_product_extract"]

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProductSpec:
    """One Level 2 or Level 3 product as the commands name it.

    ``code`` is the name on the command line (``l2-ssm``), ``server`` the product folder code, ``kind``
    the file kind in the mirror, ``reader`` the code for ``read_l2`` or ``read_l3`` and ``tables`` the
    tables of a product with more than one (SI: ``low``, ``high``).
    """

    code: str          # CLI code, e.g. "l2-ssm"
    level: int         # 2 or 3
    server: str        # layout product, e.g. "L2-SSM", "L3-FT"
    kind: str          # mirror file kind, e.g. "l2_ssm"
    reader: str        # reader product code: SSM, FT, SI, FB, SWS
    tables: tuple[str, ...] = ()   # SI: ("low", "high")


PRODUCTS: dict[str, ProductSpec] = {s.code: s for s in (
    ProductSpec("l2-ssm", 2, "L2-SSM", "l2_ssm", "SSM"),
    ProductSpec("l2-ft", 2, "L2-FT", "l2_ft", "FT"),
    ProductSpec("l2-si", 2, "L2-SI", "l2_si", "SI", ("low", "high")),
    ProductSpec("l2-fb", 2, "L2-FB", "l2_fb", "FB"),
    ProductSpec("l2-sws", 2, "L2-SWS", "l2_sws", "SWS"),
    ProductSpec("l3-ssm", 3, "L3-SSM", "l3_ssm", "SSM"),
    ProductSpec("l3-ft", 3, "L3-FT", "l3_ft", "FT"),
    ProductSpec("l3-fb", 3, "L3-FB", "l3_fb", "FB"),
)}


def get_spec(code: str) -> ProductSpec:
    """Product from its code, e.g. ``l2-ssm`` or ``l3_ft``; ``ValueError`` for an unknown code."""
    c = code.lower().replace("_", "-")
    if c not in PRODUCTS:
        raise ValueError(f"unknown product {code!r}; known: {', '.join(PRODUCTS)}")
    return PRODUCTS[c]


def items(spec: ProductSpec, start, end, sats=(1, 2)) -> list:
    """Granules (Level 2) or files (Level 3) of a product between two days, both included."""
    if spec.level == 3:
        return list(l3_items_between(spec.server, start, end))
    return list(granules_between(start, end, tuple(sats), spec.server))


def table_name(spec: ProductSpec, table: str | None = None) -> str:
    if spec.tables:
        return f"{spec.code.replace('-', '_')}_{table or spec.tables[0]}"
    return spec.code.replace("-", "_")


def local_file(spec: ProductSpec, item, mirror_dir) -> Path | None:
    return mirror.find_local(mirror_dir, item, spec.kind)


def read_item(spec: ProductSpec, path: str | Path, aoi: AOI | None = None, table: str | None = None,
              per_channel: bool = False, keep_empty: bool = False, stats: dict | None = None):
    """Read one local product file: DataFrame (L2, L3 SSM) or xarray Dataset (L3 FT, FB)."""
    bbox = aoi.bbox if aoi is not None else None
    if spec.level == 2:
        from pysgras.missions.hydrognss.l2 import read_l2

        df = read_l2(path, product=spec.reader, bbox=bbox, table=table, channels=per_channel,
                     drop_empty=not keep_empty, stats=stats)
        if aoi is not None and aoi.geometry is not None and len(df):
            df = clip(df, aoi)
        return df
    from pysgras.missions.hydrognss.l3 import read_l3

    out = read_l3(path, product=spec.reader, bbox=bbox, stats=stats)
    if isinstance(out, pd.DataFrame):
        if not keep_empty:
            out = out[out["ssm"].notna()].reset_index(drop=True)
        if aoi is not None and aoi.geometry is not None and len(out):
            out = clip(out, aoi)
    return out


def _netcdf_ready(ds):
    """Copy with attribute and variable types NetCDF accepts (bool -> int8, None -> '')."""
    out = ds.copy()
    for k in list(out.data_vars):
        if out[k].dtype == bool:
            out[k] = out[k].astype("int8")
            out[k].attrs["flag_values"] = [0, 1]
            out[k].attrs["flag_meanings"] = "false true"
    for obj in [out] + [out[k] for k in out.variables]:
        for k, v in list(obj.attrs.items()):
            if v is None:
                obj.attrs[k] = ""
            elif isinstance(v, (bool, np.bool_)):
                obj.attrs[k] = int(v)
            elif not isinstance(v, (str, int, float, list, tuple, np.ndarray, np.number)):
                obj.attrs[k] = str(v)
    return out


def _write(spec: ProductSpec, item, obj, out_root: Path, tname: str, gattrs: dict) -> tuple[Path, int]:
    if isinstance(obj, pd.DataFrame):
        sat = str(obj["sat_id"].iloc[0]) if "sat_id" in obj and len(obj) else getattr(item, "sat_id", "")
        day = item.day
        path = write_points(obj, out_root / tname, item.id, "HydroGNSS", sat.replace(",", "+"), day.year,
                            day.month, metadata=gattrs, canonical=False)
        return path, len(obj)
    d = out_root / tname
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{item.id}.nc"
    tmp = d / f".{item.id}.nc.tmp"
    _netcdf_ready(obj).to_netcdf(tmp)
    tmp.replace(path)
    first = next((v for v in obj.data_vars if obj[v].dtype.kind == "f"), None)
    n = int(np.isfinite(obj[first].values).sum()) if first else 0  # cells with a value
    return path, n


def outside_aoi(index_dir: str | Path | None, item, bbox) -> bool:
    """True if the L1 track index shows that no track of this L2 granule can cross ``bbox``.

    An L2 file uses the track groups of the L1 granule it was made from, at the same positions
    (reference notes 11), so the L1 track index also tells which L2 granules lie outside an AOI.
    Only a complete index of the granule counts; without one the answer is False and the granule
    is processed as usual.
    """
    if not index_dir or bbox is None or not isinstance(item, Granule):
        return False
    l1 = Granule(item.day, item.hour, item.sat, "L1", item.mission)
    got = trackindex.load(trackindex.index_path(index_dir, l1))
    if got is None:
        return False
    entries, meta = got
    if not trackindex.is_complete(entries, meta):
        return False
    return not any(trackindex.may_hit(e, bbox) for e in entries.values())


def run_product_extract(
    product: str,
    start,
    end,
    aoi: AOI,
    out_root: str | Path,
    sats: tuple[int, ...] = (1, 2),
    *,
    settings: Settings | None = None,
    table: str | None = None,
    per_channel: bool = False,
    keep_empty: bool = False,
    download: bool = True,
    mirror_dir: str | Path | None = None,
    force: bool = False,
    progress: bool = False,
    index_dir: str | Path | None = "settings",
) -> dict[str, int]:
    """Extract one L2 or L3 product for a period (resumable).

    Missing files are downloaded into the mirror first (``download=False``: mirror only, files not
    mirrored are counted as ``not_mirrored`` and left for a later run). Returns status counts:
    done, empty (nothing inside the AOI or no retrieval), missing (not on the server), failed,
    not_mirrored, skipped_index, plus ``downloaded_mb``.

    ``index_dir``: L1 track index directory ("settings" = from the config, default data/index; None
    disables it). L2 granules whose complete index has no track crossing the AOI are not downloaded
    or read; they are marked empty in the manifest and counted as ``skipped_index``. The 25 Hz SI
    table is never skipped this way: in L1B-CC 2.1.7.2 its samples can lie off the 1 Hz track path.
    """
    spec = get_spec(product)
    if table and table not in spec.tables:
        raise ValueError(f"{spec.code} tables: {spec.tables or 'none'}; got {table!r}")
    if per_channel and spec.reader != "SWS":
        raise ValueError("per_channel applies to l2-sws only")
    settings = settings or load_settings()
    mdir = Path(mirror_dir or settings.mirror_dir or "data/raw")
    out_root = Path(out_root)
    tname = table_name(spec, table) + ("_channels" if per_channel else "")
    manifest = Manifest(out_root / f"_manifest_{tname}.sqlite")
    done = set() if force else manifest.finished()
    todo = [it for it in items(spec, start, end, sats) if it.id not in done]
    log.info("%s: %d files to process (%d already finished), table %s", spec.code, len(todo), len(done),
             tname)
    counts = {"done": 0, "empty": 0, "missing": 0, "failed": 0, "not_mirrored": 0, "skipped_index": 0,
              "downloaded_mb": 0.0}
    if index_dir == "settings":
        index_dir = settings.index_dir or None
    use_index = bool(index_dir) and spec.level == 2 and table != "high"
    client = None
    t_start = time.perf_counter()
    try:
        for it in todo:
            t0 = time.perf_counter()
            if use_index and outside_aoi(index_dir, it, aoi.bbox):
                manifest.mark(it.id, "empty", 0, 0, time.perf_counter() - t0,
                              "track index: no track crosses the AOI")
                counts["skipped_index"] += 1
                continue
            path = local_file(spec, it, mdir)
            if path is None:
                if not download:
                    counts["not_mirrored"] += 1
                    continue
                if client is None:
                    from pysgras.access.sftp import SFTPClient

                    client = SFTPClient(settings).connect()
                rec = mirror.fetch(client, it, [spec.kind], mdir, progress=progress)[0]
                if rec["status"] == "missing":
                    manifest.mark(it.id, "missing", 0, 0, time.perf_counter() - t0, "not on the server")
                    counts["missing"] += 1
                    continue
                if rec["status"] == "failed":
                    manifest.mark(it.id, "failed", 0, 0, time.perf_counter() - t0, rec.get("message", ""))
                    counts["failed"] += 1
                    continue
                if rec["status"] == "downloaded":
                    counts["downloaded_mb"] += rec["mb"]
                path = local_file(spec, it, mdir)
            st: dict = {}
            try:
                obj = read_item(spec, path, aoi, table, per_channel, keep_empty, st)
                empty = (len(obj) == 0) if isinstance(obj, pd.DataFrame) else (
                    0 in obj.sizes.values() or all(not np.isfinite(obj[v].values).any()
                                                   for v in obj.data_vars if obj[v].dtype.kind == "f"))
                if empty:
                    manifest.mark(it.id, "empty", 0, 0, time.perf_counter() - t0, "")
                    counts["empty"] += 1
                    continue
                out_path, n = _write(spec, it, obj, out_root, tname, st.get("granule_attrs") or {})
                msg = "; ".join(st.get("warnings") or [])
                manifest.mark(it.id, "done", n, out_path.stat().st_size, time.perf_counter() - t0, msg)
                counts["done"] += 1
                log.info("%s done n=%d %.1f s %s", it.id, n, time.perf_counter() - t0, msg)
            except Exception as e:  # keep going; failed items are retried by the next run
                manifest.mark(it.id, "failed", 0, 0, time.perf_counter() - t0, f"{type(e).__name__}: {e}")
                counts["failed"] += 1
                log.warning("%s failed: %s: %s", it.id, type(e).__name__, e)
    finally:
        if client is not None:
            client.close()
        manifest.close()
    counts["downloaded_mb"] = round(counts["downloaded_mb"], 1)
    log.info("%s finished: %s in %.0f s", spec.code, counts, time.perf_counter() - t_start)
    return counts


def item_for(spec: ProductSpec, day, hour: int = 6, sat: int = 1):
    """The granule (L2) or L3 item of a day, hour and satellite."""
    d = pd.Timestamp(day).date()
    if spec.level == 3:
        return L3Item(d.replace(day=1) if spec.server == "L3-FB" else d, spec.server)
    return Granule(d, hour, sat, spec.server)
