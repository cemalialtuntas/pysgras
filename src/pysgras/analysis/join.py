"""Join L2 product tables to L1 points (or the 25 Hz coherent table) of the same granules.

L1 and L2 tables share the key columns ``sat_id``, ``granule_id``, ``track_id`` and ``time``: an L2
file uses the track groups and the time stamps of the L1 merged file it was made from. On HG1
2026-08-01 H06 (L1Merge 1.4.4.1, same version behind all five L2 products) every L2 row of SSM, FT,
SI, FB and SWS has an L1 epoch with the same track id and time, at the same position, and the SI
25 Hz table matches channel 0 (L1 LHCP) of the L1 coherent table sample by sample. Where the L2 was
made from another L1 processing (June 2026, notes 09 A55), a time tolerance helps.

Granule ids differ only in the product part (``HG1_L1_20260801_H06``, ``HG1_L2-SSM_20260801_H06``),
so the join uses the granule key ``HG1_20260801_H06``.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

__all__ = ["granule_key", "join_l2", "join_products"]

_GKEY = re.compile(r"^(HG\d)_[A-Z0-9-]+_(\d{8}_H\d{2})$")
_DROP = ("mission", "granule_id", "product", "sat_id", "track_id", "time")


def granule_key(gid) -> str:
    """'HG1_20260801_H06' from 'HG1_L1_20260801_H06' or 'HG1_L2-SSM_20260801_H06'; '' otherwise."""
    m = _GKEY.match(str(gid)) if gid is not None else None
    return f"{m.group(1)}_{m.group(2)}" if m else ""


def _haversine_km(lat1, lon1, lat2, lon2) -> np.ndarray:
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dlat, dlon = p2 - p1, np.radians(np.asarray(lon2, float) - np.asarray(lon1, float))
    a = np.sin(dlat / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlon / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def _keys(df: pd.DataFrame, use_sat: bool, use_granule: bool, extra: tuple[str, ...]) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    if use_sat:
        out["_sat"] = df["sat_id"].astype(str).to_numpy()
    if use_granule:
        out["_gkey"] = df["granule_id"].map(granule_key).to_numpy()
    out["_track"] = df["track_id"].astype("int64").to_numpy()
    for k in extra:
        out[f"_x_{k}"] = df[k].to_numpy()
    out["_time"] = pd.to_datetime(df["time"], utc=True).to_numpy()
    return out


def join_l2(
    l1: pd.DataFrame,
    l2: pd.DataFrame,
    prefix: str | None = None,
    tolerance: str | pd.Timedelta | None = None,
    columns: list[str] | None = None,
    extra_keys: tuple[str, ...] = (),
    stats: dict | None = None,
) -> pd.DataFrame:
    """L1 table with the columns of an L2 table of the same granules added (left join).

    Keys: ``sat_id`` and the granule key when both tables carry them, ``track_id``, ``time`` and any
    ``extra_keys`` (e.g. ``("channel",)`` for the SWS per-channel table). ``tolerance`` (e.g.
    ``"0.5s"``, ``"20ms"``) matches the nearest L2 time within the tolerance instead of equal times.
    L2 columns get ``prefix`` (default: the L2 product code in lower case and ``_``, e.g. ``ssm_``);
    ``columns`` limits the added L2 columns. Adds ``<prefix>dist_km`` (L1 to L2 position) and
    ``<prefix>matched``. Several L1 rows of one epoch (channels) receive the same L2 row.
    ``stats`` receives the number of matched rows and the keys used.
    """
    st = stats if stats is not None else {}
    if prefix is None:
        code = str(l2["product"].iloc[0]) if "product" in l2 and len(l2) else "l2"
        prefix = code.lower().replace("l3-", "l3").replace("-", "") + "_"
    use_sat = bool("sat_id" in l1 and "sat_id" in l2 and (l1["sat_id"].astype(str) != "").all()
                   and (l2["sat_id"].astype(str) != "").all())
    use_granule = bool("granule_id" in l1 and "granule_id" in l2
                       and (l1["granule_id"].map(granule_key) != "").all()
                       and (l2["granule_id"].map(granule_key) != "").all())
    k1 = _keys(l1, use_sat, use_granule, extra_keys)
    k2 = _keys(l2, use_sat, use_granule, extra_keys)
    by = [c for c in k1.columns if c != "_time"]
    if k2.duplicated(by + ["_time"]).any():
        raise ValueError("the L2 table has several rows per key; add extra_keys (e.g. ('channel',))")
    keep = [c for c in (columns or list(l2.columns)) if c not in _DROP]
    right = pd.concat([k2, l2[keep].add_prefix(prefix)], axis=1)
    right[f"{prefix}matched"] = True
    left = k1.assign(_row=np.arange(len(l1)))
    if tolerance is None or pd.Timedelta(tolerance) == pd.Timedelta(0):
        m = left.merge(right, on=by + ["_time"], how="left")
    else:
        left = left.sort_values("_time")
        right = right.sort_values("_time")
        m = pd.merge_asof(left, right, on="_time", by=by, tolerance=pd.Timedelta(tolerance),
                          direction="nearest")
    m = m.sort_values("_row")
    added = [c for c in right.columns if c not in k2.columns]
    out = l1.copy()
    for c in added:
        out[c] = m[c].set_axis(out.index)  # keeps nullable and categorical dtypes
    out[f"{prefix}matched"] = out[f"{prefix}matched"].astype("boolean").fillna(False)
    lat2, lon2 = f"{prefix}sp_lat", f"{prefix}sp_lon"
    if lat2 in out and "sp_lat" in out:
        out[f"{prefix}dist_km"] = _haversine_km(out["sp_lat"].to_numpy(float), out["sp_lon"].to_numpy(float),
                                                pd.to_numeric(out[lat2]).to_numpy(float),
                                                pd.to_numeric(out[lon2]).to_numpy(float))
        out = out.drop(columns=[lat2, lon2])
    st.update(rows=len(out), matched=int(out[f"{prefix}matched"].sum()), l2_rows=len(l2),
              keys=["sat_id"] * use_sat + ["granule"] * use_granule + ["track_id", *extra_keys, "time"],
              tolerance=None if tolerance is None else str(pd.Timedelta(tolerance)), prefix=prefix)
    return out


def join_products(l1: pd.DataFrame, tables: dict[str, pd.DataFrame], tolerance=None,
                  stats: dict | None = None) -> pd.DataFrame:
    """Join several L2 tables, ``{prefix: table}`` (prefix without the trailing underscore)."""
    out = l1
    for name, t in tables.items():
        st: dict = {}
        out = join_l2(out, t, prefix=f"{name}_", tolerance=tolerance, stats=st)
        if stats is not None:
            stats[name] = st
    return out
