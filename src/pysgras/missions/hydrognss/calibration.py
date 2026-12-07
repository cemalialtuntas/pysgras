"""Readers for the L1a calibration files of a granule: direct-signal power and blackbody DDMs.

``directSignalPower{L1E1,L5E5}.nc`` holds one row per second and transmitter tracked by the zenith
antenna: signal and noise power counts, system gain and its compensations, antenna and receiver
noise temperatures, modelled and measured EIRP, geometry and internal temperatures.
``blackbody*.nc`` holds one row per blackbody DDM of one front end (four nadir, two zenith), with
the DDM itself, its scaling and the noise mean over the whole DDM.

Both are flat files (no groups). Names, units and version notes are in ``varmaps/l1a_aux_v1.yaml``;
``optional_vars`` exist only in some L1a versions and are not created when absent.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pandas as pd
import yaml

from pysgras.missions.hydrognss import MISSION
from pysgras.missions.hydrognss.l1 import _attr, _get, _label, _read, to_time

__all__ = ["read_blackbody", "read_blackbody_ddms", "read_blackbody_dir", "read_direct_signal", "summary"]

AUX_VARMAP = "l1a_aux_v1.yaml"
BB_PATTERN = "blackbody*.nc"
EVENT_GAP_S = 5.0     # DDMs of one blackbody burst are 1 s apart; bursts are minutes apart


def load_aux_varmap(source: str | Path | dict | None = None) -> dict:
    if isinstance(source, dict):
        return source
    if source is None:
        text = resources.files("pysgras.missions.hydrognss.varmaps").joinpath(AUX_VARMAP).read_text("utf-8")
    else:
        text = Path(source).read_text(encoding="utf-8")
    return yaml.safe_load(text)


def file_kind(source) -> str | None:
    """'direct' or 'blackbody' from the file content (None for other files)."""
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        return _kind(f)


def _kind(f) -> str | None:
    if "BlackbodyType" in f.attrs and "DDM" in f:
        return "blackbody"
    if "SignalPower" in f and "DateTime" in f:
        return "direct"
    return None


def _columns(f, spec: dict, n: int, all_vars: bool, stats: dict) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    used: set[str] = set()
    missing, present = [], []
    for table, required in ((spec.get("vars") or {}, True), (spec.get("optional_vars") or {}, False)):
        for col, native in table.items():
            ds = _get(f, native)
            if ds is None or ds.ndim != 1 or ds.shape[0] != n:
                if required:
                    missing.append(col)
                continue
            a = _read(ds, as_float=ds.dtype.kind == "f")
            if ds.dtype.kind == "f" and ds.dtype.itemsize == 4:
                a = a.astype("float32")
            out[col] = a
            used.add(native)
            if not required:
                present.append(col)
    if all_vars:   # every other 1-D variable of the same length, under its file name
        for name, ds in f.items():
            if (isinstance(ds, h5py.Dataset) and name not in used and ds.ndim == 1 and ds.shape[0] == n
                    and name != spec["time"]["var"]):
                out[name] = _read(ds, as_float=ds.dtype.kind == "f")
    stats.update(missing=missing, optional_present=present)
    return out


def _gnss_system(svn: np.ndarray) -> pd.Categorical:
    return pd.Categorical(np.where(np.asarray(svn) > 100, "Galileo", "GPS"), categories=["GPS", "Galileo"])


def read_direct_signal(source, varmap=None, start=None, end=None, prns=None, all_vars: bool = False,
                       stats: dict | None = None) -> pd.DataFrame:
    """Direct-signal table of one ``directSignalPower*.nc`` file.

    ``start``/``end`` (UTC, end exclusive) and ``prns`` select rows after reading. ``all_vars`` adds
    the unmapped 1-D variables (receiver and transmitter state vectors) under their file names.
    ``gnss_system`` is derived from SVN (> 100 Galileo), which matches the metadata track attributes.
    """
    spec = load_aux_varmap(varmap)["direct_signal"]
    st: dict = {}
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        if _kind(f) != "direct":
            raise ValueError(f"not a direct-signal file: {source}")
        tvar = f[spec["time"]["var"]]
        n = tvar.shape[0]
        t = to_time(_read(tvar), spec["time"]["units"])
        cols = _columns(f, spec, n, all_vars, st)
        signal = _label(_attr(f, spec.get("name_attr")), spec.get("signal"))
        version = _attr(f, "L1a_ProcessorVersion")
    df = pd.DataFrame({"time": t, **cols})
    df.insert(0, "mission", MISSION)
    df.insert(1, "signal", pd.Categorical([signal] * len(df)) if signal else None)
    if "svn" in df:
        df.insert(df.columns.get_loc("svn") + 1, "gnss_system", _gnss_system(df["svn"]))
    sel = np.ones(len(df), dtype=bool)
    if start is not None:
        sel &= (df["time"] >= pd.Timestamp(start, tz="UTC")).to_numpy()
    if end is not None:
        sel &= (df["time"] < pd.Timestamp(end, tz="UTC")).to_numpy()
    if prns is not None and "prn" in df:
        sel &= df["prn"].isin(list(prns)).to_numpy()
    df = df.loc[sel].reset_index(drop=True)
    df.attrs["l1a_version"] = version
    if stats is not None:
        stats.update(st, rows_file=n, rows=len(df), l1a_version=version)
    return df


def read_blackbody(source, varmap=None, all_vars: bool = False, stats: dict | None = None) -> pd.DataFrame:
    """Blackbody table of one ``blackbody*.nc`` file: one row per DDM, without the DDM pixels.

    ``event`` numbers the bursts (DDMs less than EVENT_GAP_S apart); ``front_end_name`` is the
    front-end label (NadirL1E1LHCP ... ZenithL5E5). Use ``read_blackbody_ddms`` for the pixels.
    """
    spec = load_aux_varmap(varmap)["blackbody"]
    st: dict = {}
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        if _kind(f) != "blackbody":
            raise ValueError(f"not a blackbody file: {source}")
        tvar = f[spec["time"]["var"]]
        n = tvar.shape[0]
        t = to_time(_read(tvar), spec["time"]["units"])
        cols = _columns(f, spec, n, all_vars, st)
        bb_type = _attr(f, spec.get("type_attr"))
        version = _attr(f, "L1a_ProcessorVersion")
    names = {int(k): v for k, v in (spec.get("front_ends") or {}).items()}
    df = pd.DataFrame({"time": t, **cols})
    order = np.argsort(df["time"].to_numpy(), kind="stable")
    df = df.iloc[order].reset_index(drop=True)
    gap = df["time"].diff().dt.total_seconds().to_numpy()
    df.insert(1, "event", np.cumsum(np.r_[True, gap[1:] > EVENT_GAP_S]).astype("int32") - 1)
    df.insert(0, "mission", MISSION)
    df["bb_type"] = np.full(len(df), -1 if bb_type is None else int(bb_type), dtype="int16")
    if "front_end" in df:
        df["front_end_name"] = pd.Categorical([names.get(int(v), str(v)) for v in df["front_end"]],
                                              categories=list(names.values()))
    df.attrs["l1a_version"] = version
    if stats is not None:
        stats.update(st, rows=len(df), events=int(df["event"].max() + 1) if len(df) else 0,
                     l1a_version=version)
    return df


def read_blackbody_ddms(source, varmap=None) -> tuple[np.ndarray, pd.DatetimeIndex]:
    """Blackbody DDMs in power counts (DDM / 65535 x DDMOutputNumericalScaling), shape
    (n, Doppler 20, delay 52), float32, in file order, with their times."""
    spec = load_aux_varmap(varmap)["blackbody"]
    opened = source if not isinstance(source, (str, Path)) else str(source)
    with h5py.File(opened, "r") as f:
        raw = np.asarray(f[spec["ddm"]][()], dtype="float32")
        scale = np.asarray(f[spec["vars"]["ddm_scaling"]][()], dtype="float32")
        t = to_time(_read(f[spec["time"]["var"]]), spec["time"]["units"])
    return raw / np.float32(65535.0) * scale[:, None, None], t


def read_blackbody_dir(directory: str | Path, varmap=None, all_vars: bool = False) -> pd.DataFrame:
    """All ``blackbody*.nc`` files of one granule folder in one table (sorted by time)."""
    files = sorted(Path(directory).glob(BB_PATTERN))
    if not files:
        raise FileNotFoundError(f"no {BB_PATTERN} in {directory}")
    frames = []
    for p in files:
        d = read_blackbody(p, varmap, all_vars)
        d["file"] = p.name
        frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    for col in ("mission", "file"):
        df[col] = df[col].astype("category")
    df = df.sort_values(["time", "front_end"], kind="stable", ignore_index=True)
    return df


def summary(source) -> dict[str, Any]:
    """Short description of one calibration file (kind, rows, time span, versions)."""
    kind = file_kind(source)
    if kind == "direct":
        df = read_direct_signal(source)
        extra = {"signal": str(df["signal"].iloc[0]) if len(df) else "",
                 "transmitters": int(df["svn"].nunique())}
    elif kind == "blackbody":
        df = read_blackbody(source)
        extra = {"front_end": str(df["front_end_name"].iloc[0]) if len(df) else "",
                 "events": int(df["event"].nunique())}
    else:
        raise ValueError(f"not a direct-signal or blackbody file: {source}")
    return {"kind": kind, "rows": len(df), "start": df["time"].min(), "end": df["time"].max(),
            "l1a_version": df.attrs.get("l1a_version"), **extra}


