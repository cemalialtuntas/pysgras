"""Reader for HydroGNSS ``metadata_L1_merged.nc`` -> canonical specular-point table.

Works on a local path or on any seekable file object (e.g. a remote file over
SFTP wrapped in ``BlockCacheFile``), using h5py.

Access pattern, chosen to touch as little of the file as possible:
  1. Each track: specular point latitude only; skip if no epoch in the AOI latitude band.
  2. Then longitude; skip if no point in the bbox.
  3. Remaining tracks: all mapped variables, channel by channel.

An optional root prefilter (``candidate_tracks``) exists but is disabled: the root
``ActiveTracks`` ids do not match the track group ``TrackID`` at the same epoch
(diagnosed 2026-11-25), so it misses tracks.

Native names come from a version varmap (see ``varmaps/``).
"""

from __future__ import annotations

import logging
import re
from importlib import resources
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pandas as pd
import yaml

from pysgras.access.trackindex import lon_interval, may_hit, track_path
from pysgras.filters.spatial import as_bbox
from pysgras.missions.hydrognss import MISSION
from pysgras.missions.hydrognss.flags import BIT
from pysgras.schema import conform, empty_frame, normalize_lon

__all__ = ["build_track_index", "load_varmap", "read_l1", "read_l1_metadata", "time_reference_check"]

DEFAULT_VARMAP = "l1_merged_v1.yaml"
REGISTRY = "registry.yaml"
log = logging.getLogger(__name__)
DATENUM_UNIX_EPOCH = 719529.0  # MATLAB datenum of 1970-01-01

_TIME_FACTORS_S = {
    "second": 1.0, "seconds": 1.0, "s": 1.0, "millisecond": 1e-3, "milliseconds": 1e-3,
    "minute": 60.0, "minutes": 60.0, "hour": 3600.0, "hours": 3600.0, "day": 86400.0, "days": 86400.0,
}


# ---------------------------------------------------------------- varmap --
def load_varmap(source: str | Path | dict | None = None) -> dict:
    """Load a varmap: packaged name, a YAML path, or an already-loaded dict."""
    if isinstance(source, dict):
        return source
    if source is None:
        source = DEFAULT_VARMAP
    p = Path(source)
    if p.is_file():
        text = p.read_text(encoding="utf-8")
    else:
        pkg = resources.files("pysgras.missions.hydrognss.varmaps")
        text = pkg.joinpath(str(source)).read_text(encoding="utf-8")
    return yaml.safe_load(text)


def load_registry() -> dict:
    pkg = resources.files("pysgras.missions.hydrognss.varmaps")
    return yaml.safe_load(pkg.joinpath(REGISTRY).read_text(encoding="utf-8"))


def select_varmap(version: str | None, registry: dict | None = None) -> tuple[str, bool]:
    """Packaged varmap name for a processor version, and whether the version is known."""
    reg = registry or load_registry()
    v = str(version or "")
    for e in reg.get("entries") or []:
        if re.search(e["match"], v):
            return e["varmap"], True
    return reg.get("default", DEFAULT_VARMAP), False


def resolve_varmap(f, varmap: str | Path | dict | None) -> tuple[dict, str]:
    """Varmap for an open file: the given one, or the registry choice for the file version.

    Returns (varmap dict, name). Unknown versions use the registry default with a warning.
    """
    if varmap is not None:
        name = varmap if isinstance(varmap, str) else (str(varmap) if isinstance(varmap, Path)
                                                       else "custom")
        return load_varmap(varmap), name
    reg = load_registry()
    version = _attr(f, reg.get("version_attr", "L1Merge_ProcessorVersion"))
    name, known = select_varmap(version, reg)
    if not known:
        log.warning("unknown processor version %r: using %s; check `varmap_missing` and "
                    "`pysgras inspect`", version, name)
    return load_varmap(name), name


def _require(vm: dict) -> None:
    missing = []
    if not (vm.get("time") or {}).get("var"):
        missing.append("time.var")
    for k in ("sp_lat", "sp_lon"):
        if not (vm.get("track_vars") or {}).get(k):
            missing.append(f"track_vars.{k}")
    if missing:
        raise ValueError("varmap is incomplete: " + ", ".join(missing))


# --------------------------------------------------------------- helpers --
def _decode(v: Any) -> Any:
    if isinstance(v, (bytes, np.bytes_)):
        return v.decode("utf-8", "replace")
    if isinstance(v, np.ndarray) and v.size == 1:
        return _decode(v.reshape(-1)[0])
    if isinstance(v, np.generic):
        return v.item()
    return v


def _attr(obj, name: str | None) -> Any:
    if not name or name not in obj.attrs:
        return None
    try:
        return _decode(obj.attrs[name])
    except (OSError, TypeError):  # empty / unsupported attribute types
        return None


def _label(val: Any, table: dict | None) -> Any:
    if val is None or not table:
        return val
    s = str(val)
    if s in table:
        return table[s]
    for k, v in table.items():
        if str(k).startswith("re:") and re.search(str(k)[3:], s, re.IGNORECASE):
            return v
    return s


def _get(grp, path: str | None):
    if not path:
        return None
    try:
        obj = grp[path]
    except KeyError:
        return None
    return obj if isinstance(obj, h5py.Dataset) else None


def _read(ds, as_float: bool = True) -> np.ndarray:
    a = np.asarray(ds[()])
    if not as_float:
        return a
    if a.dtype.kind in "iu" or a.dtype.kind == "f":
        fill = ds.attrs.get("_FillValue")
        if a.dtype.kind == "f":
            a = a.astype("float64", copy=False)
            if fill is not None:
                a = np.where(a == np.asarray(fill).reshape(-1)[0], np.nan, a)
    return a


def to_time(values: np.ndarray, units: str | None) -> pd.DatetimeIndex:
    values = np.asarray(values, dtype="float64")
    ok = np.isfinite(values)
    if units == "datenum":
        # float64 datenum resolves about 10 microseconds; HydroGNSS stamps carry ms precision,
        # so round to the millisecond to remove representation noise.
        sec = np.round((values - DATENUM_UNIX_EPOCH) * 86400.0, 3)
        t0 = pd.Timestamp("1970-01-01", tz="UTC")
    elif units and " since " in units:
        unit, base = units.split(" since ", 1)
        factor = _TIME_FACTORS_S.get(unit.strip().lower())
        if factor is None:
            raise ValueError(f"unsupported time unit {unit!r}")
        sec = values * factor
        t0 = pd.Timestamp(base.strip().replace("UTC", "").strip())
        t0 = t0.tz_localize("UTC") if t0.tzinfo is None else t0.tz_convert("UTC")
    else:
        raise ValueError(f"cannot interpret time units {units!r}; set time.units in the varmap")
    ns = np.where(ok, np.round(sec * 1e9), 0).astype("int64")
    out = pd.to_datetime(t0.value + ns, utc=True)
    return out.where(ok)


def _bbox_mask(lat, lon, bbox) -> np.ndarray:
    ok = np.isfinite(lat) & np.isfinite(lon)
    if bbox is None:
        return ok
    lon_min, lat_min, lon_max, lat_max = bbox
    m = ok & (lat >= lat_min) & (lat <= lat_max)
    if lon_min <= lon_max:
        return m & (lon >= lon_min) & (lon <= lon_max)
    return m & ((lon >= lon_min) | (lon <= lon_max))


def _expand_bbox(bbox, buf: float):
    lon_min, lat_min, lon_max, lat_max = bbox
    lat0, lat1 = max(lat_min - buf, -90.0), min(lat_max + buf, 90.0)
    cos = max(np.cos(np.radians(min(max(abs(lat0), abs(lat1)), 89.0))), 0.05)
    lbuf = buf / cos
    if (lon_max - lon_min) + 2 * lbuf >= 360.0:
        return (-180.0, lat0, 180.0, lat1)
    lo = float(normalize_lon(lon_min - lbuf))
    hi = float(normalize_lon(lon_max + lbuf))
    return (lo, lat0, hi, lat1)


def candidate_tracks(f, vm: dict, bbox) -> set[str] | None:
    """Track group names possibly hitting the bbox, from root data. None = unknown (read all).

    WARNING: not reliable for HydroGNSS L1 merged v1.4.4.1 (ActiveTracks ids are not the
    track group TrackID at the same epoch). Kept for experiments; disabled in the varmap.
    """
    pf = vm.get("prefilter") or {}
    if bbox is None or not pf.get("enabled", False):
        return None
    lat_ds, lon_ds = _get(f, pf.get("subsat_lat")), _get(f, pf.get("subsat_lon"))
    if lat_ds is None or lon_ds is None:
        return None
    lat = _read(lat_ds)
    lon = normalize_lon(_read(lon_ds))
    m = _bbox_mask(lat, lon, _expand_bbox(bbox, float(pf.get("buffer_deg", 10.0))))
    if not m.any():
        return set()
    ids: set[int] = set()
    found = False
    for name in pf.get("active_tracks", []):
        ds = _get(f, name)
        if ds is None:
            continue
        found = True
        a = _read(ds, as_float=False)[m]
        ids.update(int(x) for x in np.unique(a) if 0 <= x < 1_000_000)
    if not found:
        return None
    return {f"{i:06d}" for i in ids}


def _flag_bits(grp, specs: dict, level: str, idx: np.ndarray, n_all: int,
               seen: set | None = None) -> np.ndarray:
    q = np.zeros(idx.size, dtype=np.uint64)
    for name, spec in (specs or {}).items():
        if spec.get("level", "channel") != level or name not in BIT:
            continue
        ds = _get(grp, spec.get("var"))
        if ds is None:
            continue
        if seen is not None:
            seen.add(f"flags.{name}")
        a = _read(ds, as_float=False)
        if a.ndim != 1 or a.shape[0] != n_all:
            continue
        a = a[idx]
        tv = spec.get("true_values")
        hit = np.isin(a, tv) if tv is not None else (a != 0)
        fill = ds.attrs.get("_FillValue")
        if fill is not None:
            hit &= a != np.asarray(fill).reshape(-1)[0]
        if a.dtype.kind == "f":
            hit &= np.isfinite(a)
        q |= hit.astype(np.uint64) << np.uint64(BIT[name])
    return q


def _broadcast(val: Any, n: int) -> np.ndarray:
    if isinstance(val, (int, float, np.integer, np.floating)) and not isinstance(val, bool):
        return np.full(n, val)
    return np.full(n, val, dtype=object)


# ---------------------------------------------------------------- reader --
def read_l1(
    source,
    *,
    varmap: str | Path | dict | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    granule_id: str = "",
    sat_id: str = "",
    product_version: str | None = None,
    prefilter: bool = True,
    stats: dict | None = None,
    index: dict | None = None,
) -> pd.DataFrame:
    """Read specular points (optionally inside ``bbox`` = lon_min, lat_min, lon_max, lat_max).

    ``source``: path or seekable binary file object.
    ``stats`` (optional dict) receives track counts and ``granule_attrs``: the root attributes
    listed in the varmap (processor versions, L1b flag thresholds), also in ``df.attrs``.
    ``stats["varmap_missing"]``: varmap entries (e.g. ``channel_vars.ant_temp_nadir``) not found in
    any track or channel that was read; their columns are absent or NaN. Empty when nothing was read.
    ``index`` (optional dict, see ``pysgras.access.trackindex``): per-track bounds from earlier
    reads. Tracks it rules out for ``bbox`` are skipped without touching the file; what this
    read learns (latitude, longitude, time ranges, ids) is added to it in place.
    """
    bbox = as_bbox(bbox)
    frames: list[pd.DataFrame] = []
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        vm, vm_name = resolve_varmap(f, varmap)
        _require(vm)
        tv = vm.get("track_vars") or {}
        ta = vm.get("track_attrs") or {}
        ca = vm.get("channel_attrs") or {}
        cv = vm.get("channel_vars") or {}
        labels = vm.get("labels") or {}
        flags = vm.get("flags") or {}
        tspec = vm["time"]
        track_re = re.compile(vm.get("track_group_regex", r"^[0-9]{6}$"))
        chan_re = re.compile(vm.get("channel_group_regex", r"^Channel[0-9]+$"))
        version = product_version or str(_attr(f, vm.get("version_attr")) or vm.get("version", ""))
        gattrs = granule_attrs(f, vm)
        gattrs["pysgras_varmap"] = vm_name
        groups = [g for g in f.keys() if track_re.match(g)]
        n_total = len(groups)
        cand = candidate_tracks(f, vm, bbox) if prefilter else None
        if cand is not None:
            inter = [g for g in groups if g in cand]
            if cand and not inter:  # ids do not match group names: be safe, read all
                cand = None
            else:
                groups = inter
        n_used = 0
        n_skip_index = 0
        seen: set[str] = set()
        for tname in groups:
            if index is not None and not may_hit(index.get(tname), bbox):
                n_skip_index += 1
                continue
            tg = f[tname]
            vlat = _get(tg, tv["sp_lat"])
            if vlat is None:
                continue
            lat = _read(vlat)
            ent = _index_lat(index, tname, lat)
            # Latitude first: most tracks miss the AOI latitude band, so the longitude
            # dataset (one more remote metadata + chunk read) is skipped for them.
            if bbox is not None and not ((lat >= bbox[1]) & (lat <= bbox[3])).any():
                continue
            vlon = _get(tg, tv["sp_lon"])
            if vlon is None:
                continue
            lon = normalize_lon(_read(vlon))
            if ent is not None:
                ent["lon_lo"], ent["lon_hi"] = lon_interval(lon)
                ent.update(track_path(lat, lon))
            n_all = lat.size
            keep = _bbox_mask(lat, lon, bbox)
            if not keep.any():
                continue
            idx = np.nonzero(keep)[0]
            n = idx.size
            tvar = _get(tg, tspec["var"])
            if tvar is None:
                continue
            n_used += 1
            t_all = to_time(_read(tvar), tspec.get("units") or _attr(tvar, "units"))
            if ent is not None and t_all.notna().any():
                ent["t_start"], ent["t_end"] = t_all.min(), t_all.max()
            base: dict[str, Any] = {
                "time": t_all[idx],
                "sp_lat": lat[idx],
                "sp_lon": lon[idx],
                "track_id": np.full(n, int(tname) if tname.isdigit() else -1, dtype="int32"),
            }
            for col, native in tv.items():
                if col in ("sp_lat", "sp_lon"):
                    continue
                ds = _get(tg, native)
                if ds is not None and ds.ndim == 1 and ds.shape[0] == n_all:
                    base[col] = _read(ds)[idx]
                    seen.add(f"track_vars.{col}")
            for col, native in ta.items():
                val = _label(_attr(tg, native), labels.get(col))
                if val is not None:
                    base[col] = _broadcast(val, n)
                    seen.add(f"track_attrs.{col}")
                    if ent is not None and col in ("prn", "svn", "gnss_system"):
                        ent[col] = val
            q_track = _flag_bits(tg, flags, "track", idx, n_all, seen)

            chans = [c for c in tg.keys() if chan_re.match(c) and isinstance(tg[c], h5py.Group)]
            if not chans:
                frames.append(pd.DataFrame({**base, "qflags": q_track}))
                continue
            for cname in chans:
                cg = tg[cname]
                rec = dict(base)
                digits = re.search(r"\d+", cname)
                rec["channel"] = np.full(n, int(digits.group()) if digits else -1, dtype="int16")
                for col, native in ca.items():
                    val = _label(_attr(cg, native), labels.get(col))
                    if val is not None:
                        rec[col] = _broadcast(val, n)
                        seen.add(f"channel_attrs.{col}")
                for col, native in cv.items():
                    ds = _get(cg, native)
                    if ds is not None and ds.ndim == 1 and ds.shape[0] == n_all:
                        rec[col] = _read(ds)[idx]
                        seen.add(f"channel_vars.{col}")
                rec["qflags"] = q_track | _flag_bits(cg, flags, "channel", idx, n_all, seen)
                frames.append(pd.DataFrame(rec))

    if stats is not None:
        mapped = ({f"track_vars.{c}" for c in tv if c not in ("sp_lat", "sp_lon")}
                  | {f"track_attrs.{c}" for c in ta} | {f"channel_attrs.{c}" for c in ca}
                  | {f"channel_vars.{c}" for c in cv} | {f"flags.{c}" for c in flags if c in BIT})
        missing = sorted(mapped - seen - set(vm.get("optional") or [])) if n_used else []
        stats.update(tracks_total=n_total, tracks_candidate=len(groups), tracks_used=n_used,
                     tracks_skipped_index=n_skip_index, granule_attrs=gattrs,
                     varmap_missing=missing)
    if not frames:
        out = empty_frame()
    else:
        df = pd.concat(frames, ignore_index=True)
        df["mission"] = MISSION
        df["sat_id"] = sat_id
        df["granule_id"] = granule_id
        df["product_version"] = version
        out = conform(df)
    out.attrs["granule_attrs"] = gattrs
    return out


read_l1_metadata = read_l1          # earlier name of read_l1, kept
"""Earlier name of ``read_l1``, kept for old scripts."""


def _index_lat(index: dict | None, tname: str, lat: np.ndarray) -> dict | None:
    """Record latitude range and epoch counts of a track in the index (returns its entry)."""
    if index is None:
        return None
    ent = index.setdefault(tname, {})
    ok = np.isfinite(lat)
    ent.update(n=int(lat.size), n_valid=int(ok.sum()),
               track_id=int(tname) if tname.isdigit() else -1)
    if ok.any():
        ent["lat_min"], ent["lat_max"] = float(lat[ok].min()), float(lat[ok].max())
    return ent


def build_track_index(source, varmap: str | Path | dict | None = None) -> tuple[dict, dict]:
    """Read latitude, longitude, time and transmitter ids of every track (complete index).

    Returns (entries by track group, metadata). Costs about the same as one full-AOI read of
    the positions, but no observables are read.
    """
    entries: dict = {}
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        vm, _ = resolve_varmap(f, varmap)
        _require(vm)
        tv, ta, labels = vm.get("track_vars") or {}, vm.get("track_attrs") or {}, vm.get("labels") or {}
        tspec = vm["time"]
        track_re = re.compile(vm.get("track_group_regex", r"^[0-9]{6}$"))
        version = str(_attr(f, vm.get("version_attr")) or vm.get("version", ""))
        for tname in [g for g in f.keys() if track_re.match(g)]:
            tg = f[tname]
            vlat, vlon, vt = _get(tg, tv["sp_lat"]), _get(tg, tv["sp_lon"]), _get(tg, tspec["var"])
            if vlat is None:
                continue
            lat = _read(vlat)
            ent = _index_lat(entries, tname, lat)
            if vlon is not None:
                lon = normalize_lon(_read(vlon))
                ent["lon_lo"], ent["lon_hi"] = lon_interval(lon)
                ent.update(track_path(lat, lon))
            if vt is not None:
                t = to_time(_read(vt), tspec.get("units") or _attr(vt, "units"))
                if t.notna().any():
                    ent["t_start"], ent["t_end"] = t.min(), t.max()
            for col in ("prn", "svn", "gnss_system"):
                if col in ta:
                    val = _label(_attr(tg, ta[col]), labels.get(col))
                    if val is not None:
                        ent[col] = val
    return entries, {"complete": True, "L1Merge_ProcessorVersion": version, "n_tracks": len(entries)}


def granule_attrs(f, vm: dict) -> dict:
    """Root attributes named in ``vm['granule_attrs']`` as plain Python values (missing ones skipped)."""
    out: dict = {}
    for name in vm.get("granule_attrs") or []:
        v = _attr(f, name)
        if v is None:
            continue
        if isinstance(v, float) and not np.isfinite(v):
            continue
        out[name] = v if isinstance(v, (int, float, str, bool)) else str(v)
    return out


def time_reference_check(source) -> dict:
    """Compare root datenum time with GPS week/seconds for the first epoch (UTC vs GPS time)."""
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        dn = float(np.asarray(f["IntegrationMidPointTime"][0:1])[0])
        wk = int(np.asarray(f["IntegrationMidPointTimeGPSWeeks"][0:1])[0])
        sow = float(np.asarray(f["IntegrationMidPointTimeInGPSSeconds"][0:1])[0])
        utc_offset = _attr(f, "GpsUTCOffset")
        first = _attr(f, "FirstTimeStamp")
    t_dn = to_time(np.array([dn]), "datenum")[0]
    t_gps = pd.Timestamp("1980-01-06", tz="UTC") + pd.Timedelta(weeks=wk) + pd.Timedelta(seconds=sow)
    return {
        "datenum_time": str(t_dn),
        "gps_week_sow_time": str(t_gps),
        "datenum_minus_gps_s": (t_dn - t_gps).total_seconds(),
        "GpsUTCOffset_attr": utc_offset,
        "FirstTimeStamp_attr": first,
    }
