"""Matching HydroGNSS cell values with reference data, and agreement metrics.

Matching is by UTC day and distance: the nearest reference grid point of the same day (``match_grid``), or
the cell values around a station on the same day (``match_stations``). Tables need a ``date`` or ``time``
column and a position (cell centre, specular point or ``lat``/``lon``).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from pysgras.analysis.timeseries import day_of, position_columns

__all__ = ["haversine_km", "match_grid", "match_stations", "metrics", "metrics_table"]

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1, lon1, lat2, lon2) -> np.ndarray:
    """Great-circle distance in km (arrays broadcast)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2) - np.radians(lon1)
    a = np.sin(dp / 2.0) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _distances(lat_a, lon_a, lat_b, lon_b) -> np.ndarray:
    return haversine_km(np.asarray(lat_a, dtype=float)[:, None], np.asarray(lon_a, dtype=float)[:, None],
                        np.asarray(lat_b, dtype=float)[None, :], np.asarray(lon_b, dtype=float)[None, :])


def match_grid(cells: pd.DataFrame, ref: pd.DataFrame, columns: Sequence[str], max_km: float = 30.0,
               prefix: str = "ref_", chunk: int = 2000) -> pd.DataFrame:
    """Add the values of the nearest reference grid point of the same UTC day to every row of ``cells``.

    ``columns`` are the columns of ``ref`` to copy (as ``<prefix><column>``); ``<prefix>dist_km`` is the
    distance to that point. Rows without a reference point within ``max_km`` on their day get missing
    values. With a 36 km reference grid and 25 km cells the nearest centre is at most about 26 km away.
    """
    lat_c, lon_c = position_columns(cells)
    lat_r, lon_r = position_columns(ref)
    day_c = day_of(cells).to_numpy()
    day_r = day_of(ref).to_numpy()
    n = len(cells)
    dist = np.full(n, np.nan)
    pick = np.full(n, -1, dtype="int64")
    ref_rows = pd.Series(np.arange(len(ref)), index=day_r).groupby(level=0).indices
    ref_rows = {pd.Timestamp(k): v for k, v in ref_rows.items()}
    la_r, lo_r = ref[lat_r].to_numpy(dtype=float), ref[lon_r].to_numpy(dtype=float)
    la_c, lo_c = cells[lat_c].to_numpy(dtype=float), cells[lon_c].to_numpy(dtype=float)
    for day, idx in pd.Series(np.arange(n), index=day_c).groupby(level=0).indices.items():
        r = ref_rows.get(pd.Timestamp(day))
        if r is None:
            continue
        for k in range(0, len(idx), chunk):
            sub = idx[k:k + chunk]
            d = _distances(la_c[sub], lo_c[sub], la_r[r], lo_r[r])
            j = np.argmin(d, axis=1)
            dmin = d[np.arange(len(sub)), j]
            ok = dmin <= max_km
            dist[sub[ok]] = dmin[ok]
            pick[sub[ok]] = r[j[ok]]
    out = cells.copy()
    found = pick >= 0
    for c in columns:
        src = ref[c].to_numpy()
        if src.dtype.kind in "fiub":
            vals = np.full(n, np.nan)
            vals[found] = src[pick[found]].astype(float)
        else:
            vals = np.full(n, None, dtype=object)
            vals[found] = src[pick[found]]
        out[f"{prefix}{c}"] = vals
    out[f"{prefix}dist_km"] = dist
    return out


def match_stations(cells: pd.DataFrame, stations: pd.DataFrame, value: str, radius_km: float = 50.0,
                   station_columns: Sequence[str] = ("sm_5cm",), min_cells: int = 1) -> pd.DataFrame:
    """Station days with the mean of the cell values within ``radius_km`` on the same day.

    ``stations`` has one row per station and day (``station``, ``date``, ``lat``, ``lon`` and the value
    columns, as ``reference.uscrn.read`` gives). Returns one row per station day with at least
    ``min_cells`` cell values: ``date``, ``station``, ``lat``, ``lon``, the ``station_columns``,
    ``<value>_mean``, ``<value>_median``, ``n_cells`` and ``dist_km_min``. Station days are local days and
    cell days UTC days; for daily values this difference is ignored.
    """
    lat_c, lon_c = position_columns(cells)
    v = pd.to_numeric(cells[value], errors="coerce").to_numpy(dtype=float)
    ok = np.isfinite(v)
    day_c = day_of(cells).to_numpy()[ok]
    la_c, lo_c, v = cells[lat_c].to_numpy(dtype=float)[ok], cells[lon_c].to_numpy(dtype=float)[ok], v[ok]
    groups = pd.Series(np.arange(len(v)), index=day_c).groupby(level=0).indices
    by_day = {pd.Timestamp(k): i for k, i in groups.items()}
    rows = []
    st_day = day_of(stations)
    cols = [c for c in station_columns if c in stations.columns]
    st = zip(st_day, stations["station"], stations["lat"], stations["lon"], strict=True)
    for i, (day, name, la, lo) in enumerate(st):
        idx = by_day.get(pd.Timestamp(day))
        if idx is None:
            continue
        d = haversine_km(la, lo, la_c[idx], lo_c[idx])
        near = d <= radius_km
        if int(near.sum()) < min_cells:
            continue
        vals = v[idx][near]
        row = {"date": pd.Timestamp(day), "station": name, "lat": la, "lon": lo}
        row.update({c: stations[c].iloc[i] for c in cols})
        row.update({f"{value}_mean": float(vals.mean()), f"{value}_median": float(np.median(vals)),
                    "n_cells": int(near.sum()), "dist_km_min": float(d[near].min())})
        rows.append(row)
    names = ["date", "station", "lat", "lon", *cols, f"{value}_mean", f"{value}_median", "n_cells",
             "dist_km_min"]
    return pd.DataFrame(rows, columns=names)


def metrics(x, y) -> dict:
    """Agreement of ``x`` with the reference ``y``: ``n``, ``bias`` (mean of x - y), ``rmsd``, ``ubrmsd``
    (after removing the bias) and Pearson ``r``. Pairs with a missing value are dropped."""
    x = pd.to_numeric(pd.Series(np.asarray(x)), errors="coerce").to_numpy(dtype=float)
    y = pd.to_numeric(pd.Series(np.asarray(y)), errors="coerce").to_numpy(dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    n = int(len(x))
    if n == 0:
        return {"n": 0, "bias": np.nan, "rmsd": np.nan, "ubrmsd": np.nan, "r": np.nan}
    d = x - y
    bias = float(d.mean())
    rmsd = float(np.sqrt(np.mean(d**2)))
    r = float(np.corrcoef(x, y)[0, 1]) if n > 2 and x.std() > 0 and y.std() > 0 else np.nan
    return {"n": n, "bias": bias, "rmsd": rmsd, "ubrmsd": float(np.sqrt(np.mean((d - bias) ** 2))), "r": r}


def metrics_table(df: pd.DataFrame, x: str, y: str, by: Sequence[str] = ()) -> pd.DataFrame:
    """``metrics`` of two columns for the whole table (row ``all``) and for every group of ``by``."""
    rows = [{"group": "all", **metrics(df[x], df[y])}]
    if by:
        for key, g in df.groupby(list(by), observed=True):
            key = key if isinstance(key, tuple) else (key,)
            rows.append({"group": ", ".join(str(k) for k in key), **metrics(g[x], g[y])})
    return pd.DataFrame(rows)
