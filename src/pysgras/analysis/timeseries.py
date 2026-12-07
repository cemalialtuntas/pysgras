"""Cell values, region time series and period differences.

HydroGNSS gives few values per 25 km cell and day, so time series are made for a region (or a sub-region,
a product version, a pass direction: ``by=``) from cell values, not for single cells. The same functions
take any table with a time or date column and a position: L2 SSM cells (``filters.l2quality.ssm_cells``),
L1 cells (``l1_cells``) and reference tables (``pysgras.reference``).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from pysgras.grid.ease2 import EASE2Grid, get_grid
from pysgras.missions.hydrognss.flags import any_set

__all__ = ["add_pass_direction", "l1_cells", "period_difference", "region_series", "with_cells"]

_POSITIONS = (("cell_lat", "cell_lon"), ("sp_lat", "sp_lon"), ("lat", "lon"))


def position_columns(df: pd.DataFrame) -> tuple[str, str]:
    """Names of the latitude and longitude columns: cell centre, specular point or plain ``lat``/``lon``."""
    for lat, lon in _POSITIONS:
        if lat in df.columns and lon in df.columns:
            return lat, lon
    raise KeyError("no position columns (cell_lat/cell_lon, sp_lat/sp_lon or lat/lon)")


def day_of(df: pd.DataFrame) -> pd.Series:
    """UTC day of each row (without time zone), from ``date`` if present, else from ``time``."""
    if "date" in df.columns:
        return pd.to_datetime(df["date"]).dt.normalize()
    t = df["time"]
    if t.dt.tz is not None:
        t = t.dt.tz_convert("UTC").dt.tz_localize(None)
    return t.dt.normalize()


def with_cells(df: pd.DataFrame, grid: str | EASE2Grid = "ease2-25km") -> pd.DataFrame:
    """Copy with the grid cell id in ``cell`` (kept if already there)."""
    if "cell" in df.columns:
        return df
    lat, lon = position_columns(df)
    g = get_grid(grid)
    return df.assign(cell=g.cell_id(df[lon].to_numpy(dtype=float), df[lat].to_numpy(dtype=float)))


def add_pass_direction(df: pd.DataFrame, keys: Sequence[str] = ("granule_id", "track_id")) -> pd.DataFrame:
    """Add ``pass_dir``: ``asc`` when the latitude of a track grows with time, ``desc`` when it falls.

    The direction is taken from the first and last point of each track in the table (``keys``), so it also
    works on a table cut to a box. Tracks with a single point get ``unknown``.
    """
    keys = [k for k in keys if k in df.columns]
    lat, _ = position_columns(df)
    df = df.drop(columns="pass_dir", errors="ignore")
    d = df.sort_values("time")
    ends = d.groupby(keys, observed=True, sort=False)[lat].agg(["first", "last"])
    step = (ends["last"] - ends["first"]).to_numpy()
    ends["pass_dir"] = np.where(step > 0, "asc", np.where(step < 0, "desc", "unknown"))
    return df.merge(ends[["pass_dir"]], left_on=keys, right_index=True, how="left")


def l1_cells(points: pd.DataFrame, grid: str | EASE2Grid = "ease2-25km", signal: str | None = "L1",
             pol: str | None = "LHCP", exclude: Sequence[str] = ("low_snr",),
             min_gain: float | None = None) -> pd.DataFrame:
    """Cell values of the L1 reflectivity: one row per (granule, track, cell).

    Follows the cell rule of the L2 soil-moisture product (reference notes 11): points of one track in one
    cell, L1/E1 LHCP, L1b ``LowSNR`` clear, mean of the linear reflectivity, given in dB (``refl_db``).
    Also: ``n_points``, mean ``snr``, ``inc_angle`` and ``antenna_gain_db``, mean ``time``, cell centre,
    ``ease_row``/``ease_col``. ``exclude`` lists the flag bits that reject a point; ``signal``/``pol``
    None keep all.

    ``min_gain`` (dB) keeps only points with at least this antenna gain at the specular point. At low gain
    the SNR threshold of ``LowSNR`` removes the weak reflections, so the remaining reflectivity is biased
    high (over Oklahoma and Kansas: median -21 dB at -5 to 0 dB gain, -27.5 dB above 9 dB). A threshold
    of about 5 dB removes this effect; None reproduces the L2 rule.
    """
    g = get_grid(grid)
    keep = np.isfinite(points["reflectivity"].to_numpy(dtype=float))
    if signal is not None:
        keep &= (points["signal"] == signal).to_numpy(dtype=bool)
    if pol is not None:
        keep &= (points["pol"] == pol).to_numpy(dtype=bool)
    if exclude:
        keep &= ~any_set(points["qflags"].to_numpy(), exclude)
    has_gain = "antenna_gain_db" in points.columns
    if min_gain is not None:
        if not has_gain:
            raise KeyError("min_gain needs the column antenna_gain_db")
        keep &= points["antenna_gain_db"].to_numpy(dtype=float) >= float(min_gain)
    d = points[keep]
    cell = g.cell_id(d["sp_lon"].to_numpy(dtype=float), d["sp_lat"].to_numpy(dtype=float))
    keys = [k for k in ("sat_id", "granule_id", "track_id") if k in d.columns]
    t = d["time"].dt.tz_convert("UTC") if d["time"].dt.tz is not None else d["time"].dt.tz_localize("UTC")
    t0 = t.min()
    work = pd.DataFrame({
        **{k: d[k].astype(str) if k != "track_id" else d[k] for k in keys},
        "cell": cell,
        "_lin": np.power(10.0, d["reflectivity"].to_numpy(dtype=float) / 10.0),
        "_t": (t - t0).dt.total_seconds().to_numpy(dtype=float),
        "snr": d["snr"].to_numpy(dtype=float),
        "inc_angle": d["inc_angle"].to_numpy(dtype=float),
        "antenna_gain_db": d["antenna_gain_db"].to_numpy(dtype=float) if has_gain else np.nan,
    })
    work = work[work["cell"] >= 0]
    grp = work.groupby([*keys, "cell"], observed=True, sort=False)
    out = grp.agg(_lin=("_lin", "mean"), n_points=("_lin", "size"), snr=("snr", "mean"),
                  inc_angle=("inc_angle", "mean"), antenna_gain_db=("antenna_gain_db", "mean"),
                  _t=("_t", "mean")).reset_index()
    out["time"] = t0 + pd.to_timedelta(out.pop("_t").round(3), unit="s")
    out["refl_db"] = 10.0 * np.log10(out.pop("_lin"))
    row, col = g.rowcol(out["cell"].to_numpy())
    out["ease_row"], out["ease_col"] = row.astype("int32"), col.astype("int32")
    lon, lat = g.cell_center(out["cell"].to_numpy())
    out["cell_lat"], out["cell_lon"] = lat, lon
    return out


def region_series(df: pd.DataFrame, value: str, freq: str = "1D", by: Sequence[str] = (),
                  min_count: int = 1, origin=None) -> pd.DataFrame:
    """Time series of a region: median, mean and number of the values in every time step.

    ``df`` holds one row per cell value (or station value) of the region. ``freq`` is the step ("1D", "5D",
    "7D"); steps are counted from ``origin`` (a day; default: the first day in the table), so give the same
    ``origin`` to compare several tables. ``by`` adds group columns such as ``product_version`` or
    ``pass_dir``. Steps with fewer than ``min_count`` values are dropped. Returns
    ``date`` (start of the step), the ``by`` columns, ``<value>_median``, ``<value>_mean``, ``<value>_q25``,
    ``<value>_q75`` and ``n``.
    """
    v = pd.to_numeric(df[value], errors="coerce").to_numpy(dtype=float)
    day = day_of(df)
    ok = np.isfinite(v) & day.notna().to_numpy()
    step = pd.Timedelta(freq)
    t0 = pd.Timestamp(origin).normalize() if origin is not None else day[ok].min()
    work = pd.DataFrame({"date": t0 + ((day[ok] - t0) // step) * step, "_v": v[ok]})
    for b in by:
        work[b] = df[b][ok].astype(str).to_numpy()
    grp = work.groupby(["date", *by], observed=True)["_v"]
    out = grp.agg(["median", "mean", "size"])
    out["q25"], out["q75"] = grp.quantile(0.25), grp.quantile(0.75)
    out = out.rename(columns={"median": f"{value}_median", "mean": f"{value}_mean", "size": "n",
                              "q25": f"{value}_q25", "q75": f"{value}_q75"}).reset_index()
    cols = ["date", *by, f"{value}_median", f"{value}_mean", f"{value}_q25", f"{value}_q75", "n"]
    return out[out["n"] >= min_count][cols].reset_index(drop=True)


def _period_mask(day: pd.Series, period) -> np.ndarray:
    a, b = pd.Timestamp(period[0]).normalize(), pd.Timestamp(period[1]).normalize()
    return ((day >= a) & (day <= b)).to_numpy()


def period_difference(df: pd.DataFrame, value: str, period_a, period_b,
                      grid: str | EASE2Grid = "ease2-25km", min_count: int = 1) -> pd.DataFrame:
    """Per-cell mean of ``value`` in two periods and the difference ``b - a``.

    Periods are (first day, last day), inclusive. Only cells with at least ``min_count`` values in both
    periods are returned: ``cell``, ``lat``, ``lon``, ``<value>_a``, ``<value>_b``, ``n_a``, ``n_b``,
    ``diff``. The table plots with ``pysgras.plot.maps.grid_map(table, "diff", bbox, grid)``. Use the grid
    of the data (for example "ease2-36km" for SMAP ``SPL3SMP``).
    """
    g = get_grid(grid)
    d = with_cells(df, g)
    v = pd.to_numeric(d[value], errors="coerce").to_numpy(dtype=float)
    day = day_of(d)
    cell = d["cell"].to_numpy()
    parts = []
    for tag, period in (("a", period_a), ("b", period_b)):
        m = _period_mask(day, period) & np.isfinite(v) & (cell >= 0)
        s = pd.DataFrame({"cell": cell[m], "_v": v[m]}).groupby("cell")["_v"].agg(["mean", "size"])
        parts.append(s.rename(columns={"mean": f"{value}_{tag}", "size": f"n_{tag}"}))
    out = parts[0].join(parts[1], how="inner")
    out = out[(out["n_a"] >= min_count) & (out["n_b"] >= min_count)].reset_index()
    out["diff"] = out[f"{value}_b"] - out[f"{value}_a"]
    lon, lat = g.cell_center(out["cell"].to_numpy())
    out["lat"], out["lon"] = lat, lon
    return out[["cell", "lat", "lon", f"{value}_a", f"{value}_b", "n_a", "n_b", "diff"]]
