"""Reader for the coherent-channel products (IEEC L1B-CC) of ``metadata_L1_merged.nc``.

Each channel group holds a ``Coherent`` subgroup with one sample per coherent group of 40 ms
(25 Hz) along the track: coherence coefficient, coherence flag, normalized amplitude, high
sampling rate reflectivity and the sample position. The 25 Hz samples follow their own time
variable (``Time_CoherentInt``); they cover the seconds with a DDM, so the sample count is not a
fixed multiple of the 1 Hz epochs. The 1 Hz share of coherent samples per DDM second
(``PercentageCoherenceCoefficient``) is read by the 1 Hz reader as ``coherent_fraction``.

Version differences (docs/reference/hydrognss/notes/09_discrepancies.md, section C): the
``vars`` of the varmap ``coherent`` section exist in 1.4.3.2 and 1.4.4.1; the ``optional_vars``
exist in 1.4.4.1 only (undocumented; 1 Hz values broadcast from the nearest DDM to 25 Hz).
Absent optional columns are not created.

Access pattern: for L1B-CC versions listed in the varmap ``coherent.confined_versions`` (25 Hz
samples within the 1 Hz DDM seconds), tracks are screened with the track index (if given) and
the 1 Hz specular point positions (the AOI widened by ``buffer_deg``). For other versions
(L1B-CC 2.1.7.2 in L1Merge 1.4.3.2, whose samples extend beyond the 1 Hz epochs) every channel
is screened on its own 25 Hz positions, which reads more of the file. ``stats["screening"]``
tells which mode was used.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pandas as pd

from pysgras.access.trackindex import may_hit
from pysgras.filters.spatial import as_bbox
from pysgras.missions.hydrognss import MISSION
from pysgras.missions.hydrognss.l1 import (
    _attr,
    _bbox_mask,
    _expand_bbox,
    _get,
    _label,
    _read,
    granule_attrs,
    resolve_varmap,
    to_time,
)
from pysgras.schema import normalize_lon

__all__ = ["read_coherent"]

BUFFER_DEG = 0.2   # 25 Hz samples lie between 1 Hz points about 6 km apart
FLAG_COLUMNS = ("low_quality", "low_snr", "very_low_snr", "rfi", "direct_signal_in_ddm")
GROUP_ATTRS = ("CoherentIntegrationTime", "NumberOfPixelsInMeasurementGroup", "SamplingFrequencyHz")


def _constant(val: Any, n: int, table: dict) -> np.ndarray:
    """Column of one attribute value: category codes for strings, compact integers otherwise."""
    if isinstance(val, str):
        return np.full(n, table.setdefault(val, len(table)), dtype="int16")
    table.setdefault(None, None)          # numeric column: not converted to categories
    if isinstance(val, (int, np.integer)) and -32768 <= int(val) <= 32767:
        return np.full(n, val, dtype="int16")
    return np.full(n, val)


def _confined(cc_version: Any, spec: dict) -> bool:
    """True if this L1B-CC version keeps the 25 Hz samples within the 1 Hz DDM seconds."""
    if cc_version is None:
        return False
    return any(re.search(p, str(cc_version)) for p in spec.get("confined_versions") or [])


def _spec(vm: dict) -> dict:
    spec = vm.get("coherent")
    if not spec or not (spec.get("time") or {}).get("var"):
        raise ValueError("varmap has no coherent section (coherent.time.var)")
    for k in ("sp_lat", "sp_lon"):
        if not (spec.get("vars") or {}).get(k):
            raise ValueError(f"varmap coherent.vars.{k} missing")
    return spec


def read_coherent(
    source,
    *,
    varmap: str | Path | dict | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    granule_id: str = "",
    sat_id: str = "",
    channels: tuple[int, ...] | None = None,
    index: dict | None = None,
    stats: dict | None = None,
    buffer_deg: float = BUFFER_DEG,
) -> pd.DataFrame:
    """25 Hz coherent-channel samples, optionally inside ``bbox`` (lon_min, lat_min, lon_max, lat_max).

    ``channels``: front-end numbers to read (0 L1/E1 LHCP, 1 L1/E1 RHCP, 2 L5/E5 LHCP, 3 L5/E5 RHCP);
    None reads all. ``index``: track index entries (read only). ``stats`` receives track counts,
    ``coherent_missing`` (required variables not found), ``optional_present`` and ``granule_attrs``.
    Flag columns (``low_quality`` ...) are uint8 0/1 and exist only where the file has them.
    """
    bbox = as_bbox(bbox)
    frames: list[pd.DataFrame] = []
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        vm, vm_name = resolve_varmap(f, varmap)
        spec = _spec(vm)
        tv, ta, ca = vm.get("track_vars") or {}, vm.get("track_attrs") or {}, vm.get("channel_attrs") or {}
        labels = vm.get("labels") or {}
        grp_name = spec.get("group", "Coherent")
        tspec = spec["time"]
        req, opt = spec.get("vars") or {}, spec.get("optional_vars") or {}
        track_re = re.compile(vm.get("track_group_regex", r"^[0-9]{6}$"))
        chan_re = re.compile(vm.get("channel_group_regex", r"^Channel[0-9]+$"))
        version = str(_attr(f, vm.get("version_attr")) or vm.get("version", ""))
        gattrs = granule_attrs(f, vm)
        gattrs["pysgras_varmap"] = vm_name
        groups = [g for g in f.keys() if track_re.match(g)]
        confined = _confined(_attr(f, spec.get("version_attr")), spec)
        if not confined:
            index = None          # the index describes the 1 Hz path only
        wide = _expand_bbox(bbox, buffer_deg) if bbox is not None and confined else None
        n_used = n_skip_index = n_chan = 0
        found_req: set[str] = set()
        found_opt: set[str] = set()
        cattrs: dict = {}
        codes: dict[str, dict] = {}   # string attributes: value -> category code per column
        for tname in groups:
            if index is not None and not may_hit(index.get(tname), bbox):
                n_skip_index += 1
                continue
            tg = f[tname]
            if wide is not None:
                vlat = _get(tg, tv["sp_lat"])
                if vlat is None:
                    continue
                lat1 = _read(vlat)
                if not ((lat1 >= wide[1]) & (lat1 <= wide[3])).any():
                    continue
                vlon = _get(tg, tv["sp_lon"])
                if vlon is None or not _bbox_mask(lat1, normalize_lon(_read(vlon)), wide).any():
                    continue
            n_used += 1
            tinfo: dict[str, Any] = {}
            for col, native in ta.items():
                val = _label(_attr(tg, native), labels.get(col))
                if val is not None:
                    tinfo[col] = val
            for cname in [c for c in tg.keys() if chan_re.match(c) and isinstance(tg[c], h5py.Group)]:
                digits = re.search(r"\d+", cname)
                fe = int(digits.group()) if digits else -1
                if channels is not None and fe not in channels:
                    continue
                cg = tg[cname]
                if grp_name not in cg or not isinstance(cg[grp_name], h5py.Group):
                    continue
                cc = cg[grp_name]
                tvar = _get(cc, tspec["var"])
                if tvar is None or tvar.ndim != 1 or tvar.shape[0] == 0:
                    continue
                n_all = tvar.shape[0]
                vlat, vlon = _get(cc, req["sp_lat"]), _get(cc, req["sp_lon"])
                if vlat is None or vlon is None or vlat.shape[0] != n_all or vlon.shape[0] != n_all:
                    continue
                lat = _read(vlat)
                lon = normalize_lon(_read(vlon))
                keep = _bbox_mask(lat, lon, bbox)
                if not keep.any():
                    continue
                n_chan += 1
                if not cattrs:
                    cattrs = {a: _attr(cc, a) for a in GROUP_ATTRS if _attr(cc, a) is not None}
                idx = np.nonzero(keep)[0]
                n = idx.size
                t = to_time(_read(tvar), tspec.get("units") or _attr(tvar, "units"))
                rec: dict[str, Any] = {
                    "time": t[idx],
                    "track_id": np.full(n, int(tname) if tname.isdigit() else -1, dtype="int32"),
                    "channel": np.full(n, fe, dtype="int16"),
                }
                cinfo = {col: _label(_attr(cg, native), labels.get(col)) for col, native in ca.items()}
                for col, val in {**cinfo, **tinfo}.items():
                    if val is not None:
                        rec[col] = _constant(val, n, codes.setdefault(col, {}))
                rec["sp_lat"], rec["sp_lon"] = lat[idx], lon[idx]
                found_req.update(("sp_lat", "sp_lon"))
                for table, found in ((req, found_req), (opt, found_opt)):
                    for col, native in table.items():
                        if col in ("sp_lat", "sp_lon"):
                            continue
                        ds = _get(cc, native)
                        if ds is None or ds.ndim != 1 or ds.shape[0] != n_all:
                            continue
                        raw = col in FLAG_COLUMNS or ds.dtype.kind in "iu"
                        a = _read(ds, as_float=not raw)[idx]
                        if col in FLAG_COLUMNS:
                            a = a.astype("uint8")
                        elif ds.dtype.kind == "f" and ds.dtype.itemsize == 4:
                            a = a.astype("float32")   # keep the stored precision (memory)
                        rec[col] = a
                        found.add(col)
                frames.append(pd.DataFrame(rec))
    if stats is not None:
        stats.update(tracks_total=len(groups), tracks_used=n_used, tracks_skipped_index=n_skip_index,
                     screening="track" if confined else "samples",
                     channels_read=n_chan, granule_attrs=gattrs,
                     coherent_missing=sorted(set(req) - found_req) if n_chan else [],
                     optional_present=sorted(found_opt))
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
        {"time": pd.DatetimeIndex([], tz="UTC"), "track_id": np.array([], "int32"),
         "channel": np.array([], "int16"), "sp_lat": np.array([], "float64"),
         "sp_lon": np.array([], "float64")})
    for col, table in codes.items():
        if col in df.columns and table and all(isinstance(k, str) for k in table):
            cats = sorted(table, key=table.get)
            df[col] = pd.Categorical.from_codes(df[col].fillna(-1).astype("int16").to_numpy(), cats)
    df.insert(0, "mission", MISSION)
    df.insert(1, "sat_id", sat_id)
    df.insert(2, "granule_id", granule_id)
    df.insert(3, "product_version", version)
    for col in ("mission", "sat_id", "granule_id", "product_version"):
        df[col] = df[col].astype("category")
    df = df.sort_values(["time", "track_id", "channel"], kind="stable", ignore_index=True)
    df.attrs["granule_attrs"] = gattrs
    df.attrs["coherent_attrs"] = cattrs
    return df
