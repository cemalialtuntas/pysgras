"""Revisit time per grid cell.

Consecutive 1 Hz specular points of one track fall into the same cell within
seconds, so points closer than ``min_gap`` are merged into one visit before
intervals are computed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pysgras.grid.aggregate import assign_cells
from pysgras.grid.ease2 import EASE2Grid, get_grid

__all__ = ["revisit_stats", "visits"]


def visits(df: pd.DataFrame, grid: str | EASE2Grid = "ease2-25km", min_gap: str = "30min") -> pd.DataFrame:
    """One row per (cell, visit) with the visit start time and number of points."""
    g = get_grid(grid)
    d = df if "cell" in df.columns else assign_cells(df, g)
    d = d.loc[d["cell"] >= 0, ["cell", "time"]].sort_values(["cell", "time"], kind="mergesort")
    cell = d["cell"].to_numpy()
    t = d["time"].dt.tz_localize(None).to_numpy().astype("datetime64[ns]").view("int64")
    gap = pd.Timedelta(min_gap).value
    new = np.ones(len(d), dtype=bool)
    if len(d) > 1:
        new[1:] = (cell[1:] != cell[:-1]) | ((t[1:] - t[:-1]) > gap)
    vid = np.cumsum(new) - 1
    out = pd.DataFrame({"cell": cell[new], "time": d["time"].to_numpy()[new]})
    out["n_points"] = np.bincount(vid)
    return out


def revisit_stats(
    df: pd.DataFrame, grid: str | EASE2Grid = "ease2-25km", min_gap: str = "30min"
) -> pd.DataFrame:
    """Per-cell visit count and revisit interval statistics (hours)."""
    g = get_grid(grid)
    v = visits(df, g, min_gap)
    v["dt_h"] = v.groupby("cell")["time"].diff() / pd.Timedelta("1h")
    res = v.groupby("cell").agg(
        n_visits=("time", "size"),
        revisit_median_h=("dt_h", "median"),
        revisit_mean_h=("dt_h", "mean"),
        revisit_max_h=("dt_h", "max"),
    ).reset_index()
    lon, lat = g.cell_center(res["cell"].to_numpy())
    res["lon"], res["lat"] = lon, lat
    return res
