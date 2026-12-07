"""Spatial coverage of specular points."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from pysgras.grid.aggregate import aggregate, assign_cells
from pysgras.grid.ease2 import EASE2Grid, get_grid

__all__ = ["cumulative_coverage", "days_to_fraction", "density", "target_cells"]


def density(
    df: pd.DataFrame, grid: str | EASE2Grid = "ease2-25km", by: Sequence[str] = ()
) -> pd.DataFrame:
    """Number of specular points per cell (optionally per group, e.g. by=['signal'])."""
    return aggregate(df, grid, value=None, by=by)


def target_cells(grid: str | EASE2Grid, aoi) -> np.ndarray:
    """Cells whose centre lies inside the AOI (polygon if given, else bbox)."""
    from pysgras.filters.spatial import bbox_mask, polygon_mask

    g = get_grid(grid)
    cells = g.cells_in_bbox(aoi.bbox)
    lon, lat = g.cell_center(cells)
    if aoi.geometry is not None:
        m = polygon_mask(lat, lon, aoi.geometry)
    else:
        m = bbox_mask(lat, lon, aoi.bbox)
    return cells[m]


def cumulative_coverage(
    df: pd.DataFrame,
    grid: str | EASE2Grid = "ease2-25km",
    cells: np.ndarray | None = None,
    freq: str = "1D",
    start: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Fraction of target cells observed at least once, as a function of elapsed time.

    ``cells``: denominator cell set (e.g. from target_cells). Defaults to cells hit at all.
    """
    g = get_grid(grid)
    d = df if "cell" in df.columns else assign_cells(df, g)
    d = d[d["cell"] >= 0]
    first = d.groupby("cell")["time"].min()
    if cells is not None:
        first = first[first.index.isin(cells)]
        n_target = len(np.unique(cells))
    else:
        n_target = len(first)
    t0 = pd.Timestamp(start, tz="UTC") if start is not None else d["time"].min().floor("D")
    t_end = d["time"].max().ceil("D")
    steps = pd.date_range(t0, t_end, freq=freq)
    firsts = np.sort(first.to_numpy())
    covered = np.searchsorted(firsts, steps.to_numpy(), side="right")
    return pd.DataFrame(
        {
            "time": steps,
            "elapsed_days": (steps - t0) / pd.Timedelta("1D"),
            "n_covered": covered,
            "fraction": covered / max(n_target, 1),
        }
    )


def days_to_fraction(cov: pd.DataFrame, fractions=(0.5, 0.9, 0.99)) -> dict[float, float]:
    """Days needed to reach each covered fraction of the target cells.

    ``cov`` is the table of ``cumulative_coverage``. Returns ``{fraction: elapsed days}``, NaN for a
    fraction that is never reached.
    """
    out = {}
    for f in fractions:
        hit = cov.loc[cov["fraction"] >= f, "elapsed_days"]
        out[f] = float(hit.iloc[0]) if len(hit) else float("nan")
    return out
