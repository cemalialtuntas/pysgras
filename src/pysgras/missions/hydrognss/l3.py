"""Readers for HydroGNSS Level 3 products (L3OP-SSM, L3OP-FT, L3OP-FB).

- SSM (daily, both satellites): a cell table like the L2 tables (``read_l3`` -> DataFrame) with the
  EASE-Grid 2.0 25 km row and column of every cell and its centre; ``as_map=True`` returns the same
  values as an ``xarray.Dataset`` on the grid crop (dims ``row``, ``col``).
- FT (daily file, 3-day input window): ``xarray.Dataset`` on EASE-Grid 2.0 North (dims ``y``, ``x``,
  coordinates in metres, plus 2D ``lat``/``lon``); QualityFlag split into its bit fields.
- FB (monthly file, rolling 6-month window): ``xarray.Dataset`` on EASE-Grid 2.0 global 25 km
  (dims ``row``, ``col``, 2D ``lat``/``lon`` from the file).

Coded variables keep their numeric codes in xarray (missing as NaN) with CF ``flag_values`` and
``flag_meanings``; in the SSM table they are labels as in L2. Varmaps: ``varmaps/l3_*.yaml`` chosen
through ``varmaps/l3_registry.yaml`` by the L3 processor version. Product notes:
docs/reference/hydrognss/notes/10_l2_inventory.md.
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
import xarray as xr
import yaml
from pyproj import Transformer

from pysgras.filters.spatial import as_bbox
from pysgras.grid.ease2 import get_grid
from pysgras.missions.hydrognss import MISSION
from pysgras.missions.hydrognss.l1 import _attr, _bbox_mask, load_varmap, to_time
from pysgras.missions.hydrognss.l2 import (
    _convert,
    _decode_bits,
    _derive,
    _fills,
    _first_attr,
    _missing_mask,
    _na_column,
    granule_attrs,
)
from pysgras.schema import normalize_lon

__all__ = ["l3_products", "read_l3"]

L3_REGISTRY = "l3_registry.yaml"
log = logging.getLogger(__name__)


# -------------------------------------------------------------- registry --
def load_l3_registry() -> dict:
    pkg = resources.files("pysgras.missions.hydrognss.varmaps")
    return yaml.safe_load(pkg.joinpath(L3_REGISTRY).read_text(encoding="utf-8"))


def l3_products(registry: dict | None = None) -> list[str]:
    """Level 3 product codes that ``read_l3`` knows."""
    return list((registry or load_l3_registry())["products"])


def detect_l3_product(f, name: str | None = None, registry: dict | None = None) -> str | None:
    reg = registry or load_l3_registry()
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


def select_l3_varmap(product: str, version: str | None, registry: dict | None = None) -> tuple[str, bool]:
    reg = registry or load_l3_registry()
    p = reg["products"][product]
    v = str(version or "")
    for e in p.get("entries") or []:
        if re.search(e["match"], v):
            return e["varmap"], True
    return p["default"], False


def _resolve(f, product: str, varmap) -> tuple[dict, str, Any]:
    reg = load_l3_registry()
    version = _first_attr(f, reg["products"][product].get("version_attr"))
    if varmap is not None:
        name = varmap if isinstance(varmap, str) else (str(varmap) if isinstance(varmap, Path) else "custom")
        return load_varmap(varmap), name, version
    name, known = select_l3_varmap(product, version, reg)
    if not known:
        log.warning("unknown L3 %s processor version %r: using %s", product, version, name)
    return load_varmap(name), name, version


# --------------------------------------------------------------- helpers --
def _sats(f, names) -> str:
    """'HG1,HG2' from NameOfSatellites='HydroGNSS-1,HydroGNSS-2' or Satellites=[1, 2]."""
    for n in names or []:
        if n not in f.attrs:
            continue
        v = f.attrs[n]
        v = v.decode() if isinstance(v, bytes) else v
        nums = re.findall(r"(\d+)", str(v if not isinstance(v, np.ndarray) else v.tolist()))
        if nums:
            return ",".join(f"HG{int(x)}" for x in nums)
    return ""


def _parse_time(v) -> pd.Timestamp | None:
    if v is None:
        return None
    s = str(v).strip()
    m = re.search(r"(\d{4})-(\d{2})[\\/](\d{2})[\\/]H(\d{2})", s)
    if m:
        y, mo, d, h = (int(x) for x in m.groups())
        return pd.Timestamp(year=y, month=mo, day=d, hour=h, tz="UTC")
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return pd.Timestamp(pd.to_datetime(s, format=fmt)).tz_localize("UTC")
        except (ValueError, TypeError):
            continue
    return None


def _window(f, vm) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    names = vm.get("time_attrs") or []
    if len(names) < 2:
        return None, None
    return _parse_time(_attr(f, names[0])), _parse_time(_attr(f, names[1]))


def _dataset(grp, path):
    """First existing dataset of a path or list of alternative paths."""
    for p in [path] if isinstance(path, str) else path:
        obj = grp.get(p)
        if isinstance(obj, h5py.Dataset):
            return obj
    return None


def _grid_values(ds, spec: dict) -> np.ndarray:
    """2D numeric field, missing as NaN, scale applied (codes stay numeric)."""
    raw = np.asarray(ds[()])
    a = raw.astype("float64")
    a[_missing_mask(raw, _fills(ds, spec))] = np.nan
    if "scale" in spec:
        a = a * float(spec["scale"])
    return a.astype("float32")


def _flag_attrs(spec: dict) -> dict:
    codes = spec.get("codes") or {}
    if not codes:
        return {}
    return {"flag_values": [int(k) for k in codes], "flag_meanings": " ".join(str(v) for v in codes.values())}


def _crop(lat: np.ndarray, lon: np.ndarray, bbox) -> tuple[slice, slice]:
    m = _bbox_mask(lat, normalize_lon(lon), bbox)
    if not m.any():
        return slice(0, 0), slice(0, 0)
    r = np.nonzero(m.any(axis=1))[0]
    c = np.nonzero(m.any(axis=0))[0]
    return slice(int(r[0]), int(r[-1]) + 1), slice(int(c[0]), int(c[-1]) + 1)


def _l3_id(prod: str, when: pd.Timestamp | None, monthly: bool = False) -> str:
    if when is None:
        return f"L3-{prod}"
    return f"L3-{prod}_{when:%Y%m}" if monthly else f"L3-{prod}_{when:%Y%m%d}"


# ---------------------------------------------------------------- readers --
def read_l3(
    source,
    product: str | None = None,
    *,
    varmap: str | Path | dict | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    as_map: bool = False,
    stats: dict | None = None,
) -> pd.DataFrame | xr.Dataset:
    """Read one L3 file: SSM -> DataFrame (``as_map=True``: Dataset), FT and FB -> ``xarray.Dataset``.

    ``bbox`` = (lon_min, lat_min, lon_max, lat_max): SSM keeps the cells whose mean observation position
    is inside; FT and FB are cropped to the smallest row/column window that holds every cell inside.
    ``stats`` receives ``product``, ``varmap``, ``product_version``, ``l1_version``, ``time_start``,
    ``time_end``, ``warnings``, ``varmap_missing`` and ``granule_attrs``.
    """
    bbox = as_bbox(bbox)
    st = stats if stats is not None else {}
    opened = source if not isinstance(source, (str, Path)) else str(source)
    name = str(source) if isinstance(source, (str, Path)) else getattr(source, "name", None)
    with h5py.File(opened, "r") as f:
        prod = product or detect_l3_product(f, name if isinstance(name, str) else None)
        if not prod:
            raise ValueError("cannot detect the L3 product; pass product='SSM', 'FT' or 'FB'")
        vm, vm_name, version = _resolve(f, prod, varmap)
        t0, t1 = _window(f, vm)
        ga = granule_attrs(f, vm.get("granule_attrs"))
        ga["pysgras_varmap"] = vm_name
        st.update(product=prod, varmap=vm_name, product_version=None if version is None else str(version),
                  l1_version=_first_attr(f, vm.get("l1_version_attrs")), time_start=t0, time_end=t1,
                  warnings=list(vm.get("warnings") or []), granule_attrs=ga)
        if vm.get("kind") == "cells":
            df = _read_cells(f, vm, prod, bbox, st)
            return _cells_to_map(df, vm) if as_map else df
        if as_map:
            raise ValueError(f"L3 {prod} is already gridded; as_map applies to SSM only")
        return _read_grid(f, vm, prod, bbox, st)


def _read_cells(f, vm: dict, prod: str, bbox, st: dict) -> pd.DataFrame:
    g = f[vm["group"]]
    lat = np.asarray(g[vm["lat"]][()], dtype="float64")
    lon = normalize_lon(np.asarray(g[vm["lon"]][()], dtype="float64"))
    n = lat.size
    grid = get_grid(vm["grid"])
    m = np.asarray(g[vm["map_var"]][()])
    fr, fc = np.nonzero(np.isfinite(m))
    r0 = int(np.ravel(g.attrs[vm["row_offset_attr"]])[0]) - 1
    c0 = int(np.ravel(g.attrs[vm["col_offset_attr"]])[0]) - 1
    if fr.size != n:
        st["map_mismatch"] = {"points": n, "finite_map_cells": int(fr.size)}
        row = np.full(n, -1)
        col = np.full(n, -1)
    else:
        row, col = fr + r0, fc + c0
    idx = np.nonzero(_bbox_mask(lat, lon, bbox))[0]
    cols: dict[str, Any] = {}
    tds = g.get(vm["time"]["var"])
    cols["time"] = to_time(np.asarray(tds[()], dtype="float64")[idx], vm["time"].get("units", "datenum"))
    cols["sp_lat"] = lat[idx]
    cols["sp_lon"] = lon[idx]
    cols["ease_row"] = row[idx].astype("int32")
    cols["ease_col"] = col[idx].astype("int32")
    ok = (row[idx] >= 0)
    clon, clat = np.full(idx.size, np.nan), np.full(idx.size, np.nan)
    if ok.any():
        clon[ok], clat[ok] = grid.cell_center(row[idx][ok] * grid.ncols + col[idx][ok])
    cols["cell_lat"], cols["cell_lon"] = clat, clon
    found = set()
    for col_name, spec in (vm.get("vars") or {}).items():
        ds = _dataset(g, spec["var"])
        if ds is None or ds.shape[0] != n:
            cols[col_name] = _na_column(spec, idx.size)
            continue
        found.add(col_name)
        cols[col_name] = _convert(np.asarray(ds[()])[idx], spec, _fills(ds, spec), st, col_name)
    df = pd.DataFrame(cols)
    for word, bits in (vm.get("bits") or {}).items():
        if word in df:
            for k, v in _decode_bits(df[word], bits).items():
                df[k] = v
    _derive(df, vm.get("derived") or {})
    when = None
    if st.get("time_start") is not None and st.get("time_end") is not None:
        when = st["time_start"] + (st["time_end"] - st["time_start"]) / 2
    df.insert(1, "mission", MISSION)
    df.insert(2, "sat_id", _sats(f, vm.get("sat_attrs")))
    df.insert(3, "granule_id", _l3_id(prod, when))
    df.insert(4, "product", f"L3-{prod}")
    df.insert(5, "product_version", st["product_version"])
    df.insert(6, "l1_version", None if st["l1_version"] is None else str(st["l1_version"]))
    st["varmap_missing"] = sorted(c for c in vm.get("vars") or {}
                                  if c not in found and c not in set(vm.get("optional") or []))
    st["rows"] = len(df)
    df.attrs["granule_attrs"] = st["granule_attrs"]
    return df


def _cells_to_map(df: pd.DataFrame, vm: dict) -> xr.Dataset:
    """Cell table -> Dataset on the smallest EASE-Grid crop holding the cells (dims row, col)."""
    grid = get_grid(vm["grid"])
    d = df[df["ease_row"] >= 0]
    if d.empty:
        return xr.Dataset(attrs=dict(df.attrs.get("granule_attrs", {})))
    r0, r1 = int(d["ease_row"].min()), int(d["ease_row"].max())
    c0, c1 = int(d["ease_col"].min()), int(d["ease_col"].max())
    rows, cols_ = np.arange(r0, r1 + 1), np.arange(c0, c1 + 1)
    ri, ci = d["ease_row"].to_numpy() - r0, d["ease_col"].to_numpy() - c0
    rr, cc = np.meshgrid(rows, cols_, indexing="ij")
    lon, lat = grid.cell_center(rr * grid.ncols + cc)
    data = {}
    for name in d.columns:
        if name in ("ease_row", "ease_col", "cell_lat", "cell_lon", "mission", "sat_id", "granule_id",
                    "product", "product_version", "l1_version") or name.startswith(("q_", "alg_", "aux_")):
            continue
        s = d[name]
        if name == "time":
            a = np.full(rr.shape, np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
            a[ri, ci] = s.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy()
        else:
            v = pd.to_numeric(s.astype("object"), errors="coerce").to_numpy(dtype="float64")
            if np.isnan(v).all() and s.notna().any():
                continue  # labels (no numeric form)
            a = np.full(rr.shape, np.nan, dtype="float32")
            a[ri, ci] = v
        data[name] = (("row", "col"), a)
    ds = xr.Dataset(data, coords={"row": rows, "col": cols_, "lat": (("row", "col"), lat),
                                  "lon": (("row", "col"), lon)})
    ds.attrs.update({k: v for k, v in df.attrs.get("granule_attrs", {}).items()})
    ds.attrs["grid"] = vm["grid"]
    return ds


def _read_grid(f, vm: dict, prod: str, bbox, st: dict) -> xr.Dataset:
    dims = tuple(vm.get("dims") or ("row", "col"))
    if vm.get("crs"):
        x = np.asarray(f[vm["coords"]["x"]][()], dtype="float64")
        y = np.asarray(f[vm["coords"]["y"]][()], dtype="float64")
        xx, yy = np.meshgrid(x, y)
        tr = Transformer.from_crs(vm["crs"], "EPSG:4326", always_xy=True)
        lon, lat = tr.transform(xx, yy)
        lon, lat = np.asarray(lon), np.asarray(lat)
        coords1d = {"y": y, "x": x}
    else:
        lat = np.asarray(f[vm["coords2d"]["lat"]][()], dtype="float64")
        lon = np.asarray(f[vm["coords2d"]["lon"]][()], dtype="float64")
        coords1d = {dims[0]: np.arange(lat.shape[0]), dims[1]: np.arange(lat.shape[1])}
    sr, sc = (slice(None), slice(None)) if bbox is None else _crop(lat, lon, bbox)
    data, found = {}, set()
    for name, spec in (vm.get("vars") or {}).items():
        ds = _dataset(f, spec["var"])
        if ds is None:
            continue
        found.add(name)
        a = _grid_values(ds, spec)[sr, sc]
        attrs = _flag_attrs(spec)
        for k in ("long_name", "units", "Data description"):
            if k in ds.attrs:
                attrs["long_name" if k != "units" else "units"] = _attr(ds, k)
        data[name] = (dims, a, attrs)
    for name, (src, first, nbits) in (vm.get("fields") or {}).items():
        if src not in data:
            continue
        a = data[src][1]
        ok = np.isfinite(a)
        v = np.where(ok, a, 0).astype("uint16")
        fld = ((v >> int(first)) & ((1 << int(nbits)) - 1)).astype("float32")
        fld[~ok] = np.nan
        data[name] = (dims, fld, {"long_name": f"bits {first}..{first + nbits - 1} of {src}"})
    for name, spec in (vm.get("derived") or {}).items():
        src = data.get(spec.get("from"))
        if src is None:
            continue
        codes = {v: int(k) for k, v in vm["vars"][spec["from"]]["codes"].items()}
        want = [codes[label] for label in spec.get("true_if") or [] if label in codes]
        good = np.isin(src[1], want)
        if spec.get("and_notna") in data:
            good = good & np.isfinite(data[spec["and_notna"]][1])
        data[name] = (dims, good, {"long_name": f"{spec['from']} in {spec.get('true_if')}"})
    coords = {k: (v[sr] if k == dims[0] else v[sc]) for k, v in coords1d.items()}
    coords["lat"] = (dims, lat[sr, sc])
    coords["lon"] = (dims, normalize_lon(lon[sr, sc]))
    out = xr.Dataset(data, coords=coords)
    tv = (vm.get("time") or {}).get("var")
    if tv and tv in f:
        out = out.assign_coords(time=to_time(np.asarray(f[tv][()], dtype="float64").reshape(-1)[:1],
                                             vm["time"].get("units", "datenum"))[0].tz_convert(None))
    out.attrs.update(st["granule_attrs"])
    out.attrs.update(product=f"L3-{prod}", product_version=st["product_version"] or "",
                     sat_id=_sats(f, vm.get("sat_attrs")),
                     time_start=str(st["time_start"] or ""), time_end=str(st["time_end"] or ""))
    if vm.get("crs"):
        out.attrs["crs"] = vm["crs"]
    if vm.get("grid"):
        out.attrs["grid"] = vm["grid"]
    when = st["time_end"]
    if prod == "FT" and "time" in out.coords:
        when = pd.Timestamp(out["time"].values).tz_localize("UTC")
    out.attrs["granule_id"] = _l3_id(prod, when, monthly=(prod == "FB"))
    st["varmap_missing"] = sorted(c for c in vm.get("vars") or {}
                                  if c not in found and c not in set(vm.get("optional") or []))
    st["shape"] = tuple(int(s) for s in lat[sr, sc].shape)
    return out
