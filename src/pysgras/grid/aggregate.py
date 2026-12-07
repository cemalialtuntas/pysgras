"""Cell assignment and per-cell statistics."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from pysgras.filters.spatial import as_bbox
from pysgras.grid.ease2 import EASE2Grid, get_grid

__all__ = ["aggregate", "assign_cells", "fill_gaps", "to_array"]


def assign_cells(df: pd.DataFrame, grid: str | EASE2Grid = "ease2-25km") -> pd.DataFrame:
    """Copy of the table with the column ``cell``: the grid cell of every specular point (-1 outside the
    grid)."""
    g = get_grid(grid)
    out = df.copy()
    out["cell"] = g.cell_id(df["sp_lon"].to_numpy(), df["sp_lat"].to_numpy())
    return out


def aggregate(
    df: pd.DataFrame,
    grid: str | EASE2Grid = "ease2-25km",
    value: str | None = None,
    stats: Sequence[str] = ("count", "median", "mean", "std"),
    by: Sequence[str] = (),
) -> pd.DataFrame:
    """Per-cell statistics. Without ``value`` only the point count is returned."""
    g = get_grid(grid)
    d = df if "cell" in df.columns else assign_cells(df, g)
    d = d[d["cell"] >= 0]
    keys = ["cell", *by]
    if value is None:
        res = d.groupby(keys, observed=True).size().rename("count").to_frame()
    else:
        res = d.groupby(keys, observed=True)[value].agg(list(stats))
        res.columns = [f"{value}_{s}" if s != "count" else "count" for s in res.columns]
    res = res.reset_index()
    lon, lat = g.cell_center(res["cell"].to_numpy())
    res["lon"], res["lat"] = lon, lat
    return res


def fill_gaps(agg: pd.DataFrame, column: str, grid: str | EASE2Grid = "ease2-25km", max_cells: int = 1,
              weight: str | None = "count", db: bool = False, mask=None) -> pd.DataFrame:
    """Fill empty cells of a per-cell table from the observed neighbours. For maps, not for statistics.

    An empty cell gets the mean of the observed cells within ``max_cells`` cells in row and column (a
    square window: 1 = the eight neighbours), weighted by the column ``weight`` (default ``count``, as
    ``aggregate`` returns; None or a missing column: equal weights). Observed cells keep their value.
    ``db``: the column is in dB and is averaged as linear power. ``mask``: cell ids that may be filled
    (for example land cells), so that the fill does not run into the sea; None fills every empty cell
    that has an observed neighbour.

    Returns the rows of ``agg`` plus one row per filled cell, with ``filled`` (False for observed cells),
    ``n_neighbours`` (observed cells used) and ``lon``/``lat`` of the cell centre. Filled values add no
    information: compute statistics from the rows with ``filled == False``.
    """
    g = get_grid(grid)
    out = agg.copy()
    out["filled"] = False
    k = int(max_cells)
    cell = agg["cell"].to_numpy(dtype="int64")
    v = agg[column].to_numpy(dtype=float)
    ok = np.isfinite(v) & (cell >= 0)
    if k <= 0 or not ok.any():
        return out
    w = agg[weight].to_numpy(dtype=float) if weight and weight in agg.columns else np.ones(len(agg))
    w = np.where(np.isfinite(w) & (w > 0), w, 0.0)
    x = np.power(10.0, v / 10.0) if db else v
    row, col = g.rowcol(cell[ok])
    r0, c0 = int(row.min()) - k, int(col.min()) - k
    shape = (int(row.max()) - r0 + 1 + k, int(col.max()) - c0 + 1 + k)
    wx, ww, obs = (np.zeros(shape) for _ in range(3))
    wx[row - r0, col - c0] = w[ok] * x[ok]
    ww[row - r0, col - c0] = w[ok]
    obs[row - r0, col - c0] = 1.0
    num, den, nb = (np.zeros(shape) for _ in range(3))
    pads = [np.pad(a, k) for a in (wx, ww, obs)]
    for dr in range(2 * k + 1):
        for dc in range(2 * k + 1):
            window = (slice(dr, dr + shape[0]), slice(dc, dc + shape[1]))
            num += pads[0][window]
            den += pads[1][window]
            nb += pads[2][window]
    rr, cc = np.nonzero((obs == 0) & (den > 0))
    grow, gcol = rr + r0, cc + c0
    inside = (grow >= 0) & (grow < g.nrows) & (gcol >= 0) & (gcol < g.ncols)
    new_cell = grow * g.ncols + gcol
    if mask is not None:
        inside &= np.isin(new_cell, np.asarray(list(mask), dtype="int64"))
    rr, cc, new_cell = rr[inside], cc[inside], new_cell[inside]
    val = num[rr, cc] / den[rr, cc]
    lon, lat = g.cell_center(new_cell)
    add = pd.DataFrame({"cell": new_cell, column: 10.0 * np.log10(val) if db else val, "filled": True,
                        "n_neighbours": nb[rr, cc].astype("int64"), "lon": lon, "lat": lat})
    if weight and weight in agg.columns:
        add[weight] = 0
    out["n_neighbours"] = 0
    return pd.concat([out, add], ignore_index=True).sort_values("cell").reset_index(drop=True)


def to_array(agg: pd.DataFrame, column: str, grid: str | EASE2Grid, bbox) -> tuple[np.ndarray, tuple]:
    """Dense 2-D array of one column over the bbox window, NaN where empty.

    Returns (array, (row_min, row_max, col_min, col_max)).
    """
    bbox = as_bbox(bbox)
    g = get_grid(grid)
    r0, r1, c0, c1 = g.window(bbox)
    arr = np.full((r1 - r0 + 1, c1 - c0 + 1), np.nan)
    row, col = g.rowcol(agg["cell"].to_numpy())
    ok = (row >= r0) & (row <= r1) & (col >= c0) & (col <= c1)
    arr[row[ok] - r0, col[ok] - c0] = agg[column].to_numpy()[ok]
    return arr, (r0, r1, c0, c1)
