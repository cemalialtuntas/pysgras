"""Reader for HydroGNSS Level 2 track products -> one table per product.

Products: L2OP-SSM (soil moisture), L2OP-FT (freeze/thaw), L2OP_SI (surface inundation; tables ``low``
for the 1 Hz incoherent part and ``high`` for the 25 Hz coherent part), L2OP-FB (forest biomass) and
L2OP_SWS (ocean wind speed and sea ice; optionally one row per receiver channel). All L2 files share the
layout of the L1 merged metadata: one group per track (``000000``, ...), variables along the track,
processor versions in root attributes. A product varmap (``varmaps/l2_*.yaml``), chosen through
``varmaps/l2_registry.yaml`` by the L2 processor version, maps native names to table columns.

Table layout: key columns ``KEY_COLUMNS`` shared by every product
(so that L2 rows join with L1 points on granule, track and time), then the product columns of the
varmap. Fill values become missing values, coded variables become labels, bit words are decoded
into boolean columns, ``derived`` varmap entries add convenience columns (e.g. ``agb_valid``,
``water_good``, ``sea_ice_qc``). Rows with positions outside the valid range are dropped (counted in
stats). Known product issues of a processor version are listed in the varmap ``warnings`` and returned
in ``stats['warnings']``.

Structure, versions and known product issues: docs/reference/hydrognss/notes/10_l2_inventory.md
and notes/09_discrepancies.md.
"""

from __future__ import annotations

import fnmatch
import logging
import re
from importlib import resources
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pandas as pd
import yaml

from pysgras.filters.spatial import as_bbox
from pysgras.missions.hydrognss import MISSION
from pysgras.missions.hydrognss.l1 import _attr, _bbox_mask, load_varmap, to_time
from pysgras.schema import normalize_lon

__all__ = ["products", "read_l2", "tables"]

L2_REGISTRY = "l2_registry.yaml"
log = logging.getLogger(__name__)

KEY_COLUMNS: tuple[str, ...] = (
    "time", "mission", "sat_id", "granule_id", "product", "product_version", "l1_version",
    "track_id", "sp_lat", "sp_lon",
)
_GRANULE_RE = re.compile(r"(\d{4})-(\d{2})[\\/](\d{2})[\\/]H(\d{2})")
_NUMPY_INT = {"Int8": "int8", "Int16": "int16", "Int32": "int32", "Int64": "int64",
              "UInt8": "uint8", "UInt16": "uint16", "UInt32": "uint32", "UInt64": "uint64"}


# -------------------------------------------------------------- registry --
def load_l2_registry() -> dict:
    pkg = resources.files("pysgras.missions.hydrognss.varmaps")
    return yaml.safe_load(pkg.joinpath(L2_REGISTRY).read_text(encoding="utf-8"))


def products(registry: dict | None = None) -> list[str]:
    """Product codes with a reader, e.g. ``['SSM', 'FT', 'SI', 'FB', 'SWS']``."""
    return list((registry or load_l2_registry())["products"])


def tables(product: str, registry: dict | None = None) -> list[str]:
    """Tables of a product (``['low', 'high']`` for SI, ``[]`` for single-table products)."""
    return list((registry or load_l2_registry())["products"][product].get("tables") or [])


def _pick(entry, product: str, table: str | None, reg: dict) -> str:
    if isinstance(entry, dict):
        p = reg["products"][product]
        key = table or p.get("default_table")
        if key not in entry:
            raise ValueError(f"{product} has tables {sorted(entry)}, not {table!r}")
        return entry[key]
    if table:
        raise ValueError(f"{product} has a single table; table={table!r} is not valid")
    return entry


def _first_attr(f, names) -> Any:
    for n in [names] if isinstance(names, str) else (names or []):
        v = _attr(f, n)
        if v is not None:
            return v
    return None


def detect_product(f, name: str | None = None, registry: dict | None = None) -> str | None:
    """Product code from the file name (if given) or from root attributes of an open file."""
    reg = registry or load_l2_registry()
    if name:
        base = Path(str(name)).name
        for code, p in reg["products"].items():
            if any(fnmatch.fnmatch(base, pat) for pat in p.get("file_patterns") or []):
                return code
    if f is not None:
        for code, p in reg["products"].items():
            for attr, rx in (p.get("detect") or {}).items():
                v = _attr(f, attr)
                if v is not None and re.search(rx, str(v)):
                    return code
    return None


def select_l2_varmap(product: str, version: str | None, registry: dict | None = None,
                     table: str | None = None) -> tuple[str, bool]:
    """Packaged varmap name for a product (and table) and L2 processor version, and whether it is known."""
    reg = registry or load_l2_registry()
    p = reg["products"][product]
    v = str(version or "")
    for e in p.get("entries") or []:
        if re.search(e["match"], v):
            return _pick(e["varmap"], product, table, reg), True
    return _pick(p["default"], product, table, reg), False


def resolve_l2_varmap(f, product: str, varmap: str | Path | dict | None = None,
                      table: str | None = None) -> tuple[dict, str, Any]:
    """(varmap dict, varmap name, L2 processor version) for an open file."""
    reg = load_l2_registry()
    version = _first_attr(f, reg["products"][product].get("version_attr"))
    if varmap is not None:
        name = varmap if isinstance(varmap, str) else (str(varmap) if isinstance(varmap, Path) else "custom")
        return load_varmap(varmap), name, version
    name, known = select_l2_varmap(product, version, reg, table)
    if not known:
        log.warning("unknown %s processor version %r: using %s; check stats['varmap_missing']",
                    product, version, name)
    return load_varmap(name), name, version


# --------------------------------------------------------------- helpers --
def sat_id_from_attrs(f, names) -> str:
    """'HG1' from e.g. Satellite='HydroGNSS-1' or SourceNumber=1; '' when absent."""
    v = _first_attr(f, names)
    if v is None:
        return ""
    m = re.search(r"(\d+)\s*$", str(v).replace(".0", ""))
    return f"HG{int(m.group(1))}" if m else ""


def granule_id_from_attrs(f, names, product: str, sat_id: str) -> str:
    """PySGRAS granule id (``HG1_L2-SSM_20260801_H06``) from FileIDCode / DataTag ('2026-08\\01\\H06...')."""
    for n in names or []:
        v = _attr(f, n)
        m = _GRANULE_RE.search(str(v)) if v is not None else None
        if m:
            y, mo, d, h = m.groups()
            return f"{sat_id or 'HG?'}_L2-{product}_{y}{mo}{d}_H{h}"
    return ""


def granule_attrs(f, names) -> dict:
    out: dict = {}
    for name in names or []:
        v = _attr(f, name)
        if v is None or (isinstance(v, float) and not np.isfinite(v)):
            continue
        out[name] = v if isinstance(v, (int, float, str, bool)) else str(v)
    return out


def _fills(ds, spec: dict) -> list:
    out = list(spec.get("missing") or [])
    for key in ("_FillValue", "fill_value", "missing_value"):
        if key in ds.attrs:
            try:
                out.append(np.asarray(ds.attrs[key]).reshape(-1)[0].item())
            except (TypeError, ValueError, IndexError):
                pass
    return out


def _missing_mask(raw: np.ndarray, fills: list) -> np.ndarray:
    m = np.zeros(raw.shape, dtype=bool)
    if raw.dtype.kind == "f":
        m |= ~np.isfinite(raw)
    for v in fills:
        try:
            m |= raw == v
        except (TypeError, ValueError):
            pass
    return m


def _na_column(spec: dict, n: int):
    if spec.get("codes"):
        return pd.Categorical([None] * n, categories=list(dict.fromkeys(spec["codes"].values())))
    dt = spec.get("dtype", "float32")
    if dt == "boolean" or dt in _NUMPY_INT:
        return pd.array([pd.NA] * n, dtype=dt)
    return np.full(n, np.nan, dtype=dt)


def _convert(raw: np.ndarray, spec: dict, fills: list, stats: dict, col: str):
    """Native values -> table column (missing handled, scale applied, codes labelled)."""
    miss = _missing_mask(raw, fills)
    if spec.get("codes"):
        codes = {int(k): v for k, v in spec["codes"].items()}
        cats = list(dict.fromkeys(codes.values()))
        labels = np.empty(raw.shape, dtype=object)
        for i, (v, m) in enumerate(zip(raw.tolist(), miss.tolist(), strict=True)):
            if m:
                labels[i] = None
                continue
            lab = codes.get(int(v))
            if lab is None:
                lab = f"code_{int(v)}"
                unk = stats.setdefault("unknown_codes", {}).setdefault(col, set())
                unk.add(int(v))
                if lab not in cats:
                    cats.append(lab)
            labels[i] = lab
        return pd.Categorical(labels, categories=cats)
    dt = spec.get("dtype", "float32")
    if dt == "boolean":
        vals = np.where(miss, 0, raw).astype("float64") != 0
        out = pd.array(vals, dtype="boolean")
        out[miss] = pd.NA
        return out
    if dt in _NUMPY_INT:
        vals = np.where(miss, 0, raw)
        if vals.dtype.kind == "f":
            vals = np.round(vals)
        out = pd.array(vals.astype(_NUMPY_INT[dt]), dtype=dt)
        out[miss] = pd.NA
        return out
    a = raw.astype("float64")
    a[miss] = np.nan
    if "scale" in spec:
        a = a * float(spec["scale"])
    if "offset" in spec:
        a = a + float(spec["offset"])
    return a.astype(dt)


def _decode_bits(word: pd.Series, bits: dict) -> dict:
    valid = ~word.isna().to_numpy()
    ints = word.fillna(0).to_numpy(dtype="uint64")
    out = {}
    for name, bit in bits.items():
        vals = ((ints >> np.uint64(int(bit))) & np.uint64(1)).astype(bool)
        arr = pd.array(vals, dtype="boolean")
        arr[~valid] = pd.NA
        out[name] = arr
    return out


def _attr_value(grp, spec: dict) -> Any:
    v = _attr(grp, spec["attr"])
    codes = spec.get("codes")
    if v is None or not codes:
        return v
    try:
        return codes.get(int(v), f"code_{int(v)}")
    except (TypeError, ValueError):
        return v


def _derive(df: pd.DataFrame, derived: dict) -> None:
    """Convenience columns: ``{from: col, true_if: [labels], and_notna: c2}`` -> boolean (optionally only
    where ``c2`` has a value); ``{mask: col, where_true: c}``
    or ``{mask: col, where_false: c}`` -> copy of ``col``, missing where ``c`` is not True (False)."""
    for name, spec in (derived or {}).items():
        if "from" in spec and spec["from"] in df:
            src = df[spec["from"]]
            vals = np.array(src.isin(spec.get("true_if") or []), dtype=bool)  # own copy (pandas CoW)
            if spec.get("and_notna") in df:
                vals = vals & np.array(df[spec["and_notna"]].notna(), dtype=bool)
            out = pd.array(vals, dtype="boolean")
            out[src.isna().to_numpy()] = pd.NA
            df[name] = out
        elif "mask" in spec and spec["mask"] in df:
            cond_col = spec.get("where_true") or spec.get("where_false")
            if cond_col not in df:
                continue
            want = "where_true" in spec
            cond = df[cond_col].astype("boolean")
            keep = (cond == want).fillna(False).to_numpy(dtype=bool)
            out = df[spec["mask"]].copy()
            out[~keep] = pd.NA if str(out.dtype) in ("boolean",) or str(out.dtype)[0].isupper() else np.nan
            df[name] = out


def l2_columns(vm: dict, channels: bool = False) -> list[str]:
    cols = list(KEY_COLUMNS) + (["channel"] if channels else [])
    cols += list((vm.get("track_attrs") or {}).keys()) + list(vm.get("vars") or {})
    for b in (vm.get("bits") or {}).values():
        cols += list(b)
    cols += list(vm.get("derived") or {})
    return cols


def _var_column(grp, path: str, spec: dict, idx: np.ndarray, n: int, st: dict, col: str):
    """One table column for one track (or channel); None when the variable does not exist."""
    ds = grp.get(path)
    if not isinstance(ds, h5py.Dataset):
        return None
    raw = np.asarray(ds[()])
    if raw.ndim == 0 or raw.shape[0] == 0:  # empty in this track (e.g. SI water flags)
        st.setdefault("empty_vars", {}).setdefault(col, 0)
        st["empty_vars"][col] += 1
        return _na_column(spec, idx.size)
    if raw.ndim != 1 or raw.shape[0] != n:
        st.setdefault("length_mismatch", {}).setdefault(col, 0)
        st["length_mismatch"][col] += 1
        return _na_column(spec, idx.size)
    return _convert(raw[idx], spec, _fills(ds, spec), st, col)


# ---------------------------------------------------------------- reader --
def read_l2(
    source,
    product: str | None = None,
    *,
    varmap: str | Path | dict | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    granule_id: str = "",
    sat_id: str = "",
    drop_empty: bool = False,
    table: str | None = None,
    channels: bool = False,
    stats: dict | None = None,
) -> pd.DataFrame:
    """Read one L2 file into its product table, optionally inside ``bbox``.

    ``bbox`` = (lon_min, lat_min, lon_max, lat_max).

    ``source``: path or seekable binary file object. ``product`` ('SSM', 'FT', 'SI', 'FB', 'SWS') is
    detected from the file name or root attributes when not given. ``table`` selects the table of a
    multi-table product (SI: 'low' default, 'high'). ``channels=True`` (SWS) gives one row per receiver
    channel group (column ``channel``) instead of the track-level values. ``drop_empty`` drops rows where
    all columns listed in the varmap ``empty_if_all_missing`` are missing (e.g. SSM rows without soil
    moisture or reflectivity).
    ``stats`` (optional dict) receives counts, ``varmap``, ``product_version``, ``l1_version``,
    ``varmap_missing`` (required varmap entries not found in any track read), ``length_mismatch``
    (columns whose length differs from the track positions; set missing), ``bad_position`` (rows with
    latitude or longitude outside the valid range, dropped), ``empty_vars`` (variables of length 0 in a
    track; set missing), ``warnings`` (known issues of this processor version) and ``granule_attrs``
    (also in ``df.attrs``).
    """
    bbox = as_bbox(bbox)
    st = stats if stats is not None else {}
    opened = source if not isinstance(source, (str, Path)) else str(source)
    name = str(source) if isinstance(source, (str, Path)) else getattr(source, "name", None)
    frames: list[pd.DataFrame] = []
    with h5py.File(opened, "r") as f:
        prod = product or detect_product(f, name if isinstance(name, str) else None)
        if not prod:
            raise ValueError("cannot detect the L2 product; pass product='SSM', 'FT', ...")
        vm, vm_name, version = resolve_l2_varmap(f, prod, varmap, table)
        cg = vm.get("channel_groups") or {}
        if channels and not cg:
            raise ValueError(f"{prod} has no channel groups; channels=True is not valid")
        l1_version = _first_attr(f, vm.get("l1_version_attrs"))
        sid = sat_id or sat_id_from_attrs(f, vm.get("sat_attrs"))
        gid = granule_id or granule_id_from_attrs(f, vm.get("granule_id_attrs"), prod, sid)
        ga = granule_attrs(f, vm.get("granule_attrs"))
        ga["pysgras_varmap"] = vm_name
        st.update(product=prod, table=vm.get("table"), varmap=vm_name, product_version=version,
                  l1_version=l1_version, granule_attrs=ga, warnings=list(vm.get("warnings") or []))
        for w in st["warnings"]:
            log.info("%s %s: %s", prod, version, w)
        group = (vm.get("group") or "").strip("/")
        prefix = f"{group}/" if group else ""
        tvars = vm.get("vars") or {}
        tattrs = vm.get("track_attrs") or {}
        optional = set(vm.get("optional") or [])
        found: set[str] = set()
        rx = re.compile(vm.get("track_group_regex", "^[0-9]{6}$"))
        tracks = sorted(k for k in f.keys() if rx.match(k) and isinstance(f[k], h5py.Group))
        n_read = n_bad = 0
        for tname in tracks:
            grp = f[tname]
            try:
                lat_ds, lon_ds = grp[prefix + vm["lat"]], grp[prefix + vm["lon"]]
            except KeyError:
                continue
            lat = np.asarray(lat_ds[()], dtype="float64").reshape(-1)
            lat[_missing_mask(lat, _fills(lat_ds, {}))] = np.nan
            if lat.size == 0:
                continue
            lon = np.asarray(lon_ds[()], dtype="float64").reshape(-1)
            lon[_missing_mask(lon, _fills(lon_ds, {}))] = np.nan
            if lon.size != lat.size:
                st.setdefault("length_mismatch", {}).setdefault("sp_lon", 0)
                st["length_mismatch"]["sp_lon"] += 1
                continue
            bad = (np.abs(lat) > 90.0) | (np.abs(lon) > 360.0)
            n_bad += int(bad.sum())
            lat[bad] = np.nan
            lon = normalize_lon(np.where(bad, np.nan, lon))
            idx = np.nonzero(_bbox_mask(lat, lon, bbox))[0]
            if idx.size == 0:
                continue
            n = lat.size
            n_read += 1
            cols: dict[str, Any] = {}
            tds = grp.get(prefix + vm["time"]["var"])
            if isinstance(tds, h5py.Dataset) and tds.shape and tds.shape[0] == n:
                t = np.asarray(tds[()], dtype="float64").reshape(-1)[idx]
                cols["time"] = to_time(t, vm["time"].get("units", "datenum"))
            else:
                cols["time"] = pd.DatetimeIndex([pd.NaT] * idx.size, tz="UTC")
            cols["track_id"] = np.full(idx.size, int(tname), dtype="int32")
            cols["sp_lat"] = lat[idx]
            cols["sp_lon"] = lon[idx]
            for col, spec in tattrs.items():
                cols[col] = np.full(idx.size, _attr_value(grp, spec), dtype=object)
            if channels:
                crx = re.compile(cg.get("regex", "^Channel[0-9]+$"))
                sub = (cg.get("sub") or "").strip("/")
                for cname in sorted(k for k in grp.keys() if crx.match(k)):
                    ccols = dict(cols)
                    ccols["channel"] = np.full(idx.size, int(re.sub(r"\D", "", cname) or -1), dtype="int16")
                    base = f"{prefix}{cname}/{sub + '/' if sub else ''}"
                    for col, spec in (cg.get("vars") or {}).items():
                        c = _var_column(grp, base + spec["var"], spec, idx, n, st, col)
                        if c is not None:
                            found.add(col)
                        ccols[col] = c if c is not None else _na_column(spec, idx.size)
                    frames.append(pd.DataFrame(ccols))
                continue
            for col, spec in tvars.items():
                c = _var_column(grp, prefix + spec["var"], spec, idx, n, st, col)
                if c is not None:
                    found.add(col)
                cols[col] = c if c is not None else _na_column(spec, idx.size)
            frames.append(pd.DataFrame(cols))
    st["tracks_total"] = len(tracks)
    st["tracks_read"] = n_read
    st["bad_position"] = n_bad
    used = (cg.get("vars") or {}) if channels else tvars
    st["varmap_missing"] = sorted(c for c in used if c not in found and c not in optional) if n_read else []
    columns = l2_columns(vm, channels)
    if not frames:
        st["rows"] = 0
        st["dropped_empty"] = 0
        df = pd.DataFrame({c: pd.Series(dtype="object") for c in columns})
        df.attrs["granule_attrs"] = ga
        return df
    df = pd.concat(frames, ignore_index=True)
    for col, spec in used.items():
        if spec.get("codes"):  # categories can differ between tracks after unknown codes
            df[col] = df[col].astype("category")
    for col in tattrs:
        df[col] = df[col].astype("object")
    for word, bits in (vm.get("bits") or {}).items():
        if word in df:
            for k, v in _decode_bits(df[word], bits).items():
                df[k] = v
    _derive(df, vm.get("derived") or {})
    df["mission"] = MISSION
    df["sat_id"] = sid
    df["granule_id"] = gid
    df["product"] = prod
    df["product_version"] = None if version is None else str(version)
    df["l1_version"] = None if l1_version is None else str(l1_version)
    n0 = len(df)
    if drop_empty:
        keep_cols = [c for c in vm.get("empty_if_all_missing") or [] if c in df]
        if keep_cols:
            df = df[~df[keep_cols].isna().all(axis=1)].reset_index(drop=True)
    st["dropped_empty"] = n0 - len(df)
    st["rows"] = len(df)
    if "unknown_codes" in st:
        st["unknown_codes"] = {k: sorted(v) for k, v in st["unknown_codes"].items()}
    df = df[[c for c in columns if c in df.columns]]
    df.attrs["granule_attrs"] = ga
    return df
