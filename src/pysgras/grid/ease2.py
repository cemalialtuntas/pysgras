"""EASE-Grid 2.0 global (EPSG:6933), the grid used by HydroGNSS L2/L3 and SMAP.

Grid constants follow NSIDC EASE-Grid 2.0 definitions. Cell ids are
row * ncols + col, with row 0 at the northern edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from pyproj import Transformer

from pysgras.filters.spatial import as_bbox

__all__ = ["EASE2Grid", "get_grid", "GRIDS"]


@dataclass(frozen=True)
class EASE2Grid:
    """Global cylindrical EASE-Grid 2.0 (EPSG:6933) of one cell size.

    ``cell_size`` is in metres; rows count from the north, columns from 180 degrees west. A cell is
    named by one number, ``row * ncols + col``. The grids of ``GRIDS`` are ``ease2-36km``,
    ``ease2-25km``, ``ease2-9km``, ``ease2-3km`` and ``ease2-1km``.
    """

    name: str
    cell_size: float  # metres
    ncols: int
    nrows: int

    @property
    def x0(self) -> float:
        """Projected x of the western edge of the grid in metres."""
        return -self.ncols * self.cell_size / 2.0

    @property
    def y0(self) -> float:
        """Projected y of the northern edge of the grid in metres."""
        return self.nrows * self.cell_size / 2.0

    def lonlat_to_rowcol(self, lon, lat) -> tuple[np.ndarray, np.ndarray]:
        """Row and column of the cell that contains each point; -1 for points outside the grid."""
        x, y = _fwd().transform(np.asarray(lon, dtype="float64"), np.asarray(lat, dtype="float64"))
        col = np.floor((x - self.x0) / self.cell_size)
        row = np.floor((self.y0 - y) / self.cell_size)
        bad = ~np.isfinite(col) | ~np.isfinite(row) | (col < 0) | (col >= self.ncols) | (row < 0) | (
            row >= self.nrows
        )
        col = np.where(bad, -1, col).astype("int64")
        row = np.where(bad, -1, row).astype("int64")
        return row, col

    def cell_id(self, lon, lat) -> np.ndarray:
        """Cell number of each point; -1 for points outside the grid."""
        row, col = self.lonlat_to_rowcol(lon, lat)
        return np.where(row < 0, -1, row * self.ncols + col)

    def rowcol(self, cell) -> tuple[np.ndarray, np.ndarray]:
        """Row and column of cell numbers."""
        cell = np.asarray(cell, dtype="int64")
        return cell // self.ncols, cell % self.ncols

    def cell_center(self, cell) -> tuple[np.ndarray, np.ndarray]:
        """Longitude and latitude of the centre of cells."""
        row, col = self.rowcol(cell)
        x = self.x0 + (col + 0.5) * self.cell_size
        y = self.y0 - (row + 0.5) * self.cell_size
        lon, lat = _inv().transform(x, y)
        return np.asarray(lon), np.asarray(lat)

    def window(self, bbox) -> tuple[int, int, int, int]:
        """(row_min, row_max, col_min, col_max), inclusive, covering a lon/lat bbox."""
        bbox = as_bbox(bbox)
        lon_min, lat_min, lon_max, lat_max = bbox
        lons = np.array([lon_min, lon_max, lon_min, lon_max, (lon_min + lon_max) / 2] * 3)
        lats = np.repeat([lat_min, lat_max, (lat_min + lat_max) / 2], 5)
        r, c = self.lonlat_to_rowcol(lons, lats)
        r, c = r[r >= 0], c[c >= 0]
        return int(r.min()), int(r.max()), int(c.min()), int(c.max())

    def cells_in_bbox(self, bbox) -> np.ndarray:
        """Numbers of all cells of the window that covers a bounding box."""
        r0, r1, c0, c1 = self.window(bbox)
        rr, cc = np.meshgrid(np.arange(r0, r1 + 1), np.arange(c0, c1 + 1), indexing="ij")
        return (rr * self.ncols + cc).ravel()


GRIDS: dict[str, EASE2Grid] = {
    "ease2-36km": EASE2Grid("ease2-36km", 36032.220840584, 964, 406),
    "ease2-25km": EASE2Grid("ease2-25km", 25025.2600000, 1388, 584),
    "ease2-9km": EASE2Grid("ease2-9km", 9008.055210146, 3856, 1624),
    "ease2-3km": EASE2Grid("ease2-3km", 3002.6850700487, 11568, 4872),
    "ease2-1km": EASE2Grid("ease2-1km", 1000.89502334956, 34704, 14616),
}


def get_grid(grid: str | EASE2Grid) -> EASE2Grid:
    """Grid from its name (a key of ``GRIDS``); an ``EASE2Grid`` is returned as it is."""
    return grid if isinstance(grid, EASE2Grid) else GRIDS[grid]


@lru_cache(maxsize=1)
def _fwd() -> Transformer:
    return Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)


@lru_cache(maxsize=1)
def _inv() -> Transformer:
    return Transformer.from_crs("EPSG:6933", "EPSG:4326", always_xy=True)
