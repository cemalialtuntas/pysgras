"""Block-wise point sampling of (large) rasters with rasterio.

Points are grouped by raster block, and each block is read once, which keeps
memory small even for 10 m global products split into large tiles.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np

__all__ = ["sample"]


def sample(paths: str | Path | Sequence[str | Path], lon, lat, band: int = 1, nodata=np.nan) -> np.ndarray:
    """Raster value at each point (nearest pixel), read block by block.

    ``paths`` is one raster file or a list of tiles; each point takes its value from the first tile that
    contains it. ``lon`` and ``lat`` are in degrees and are transformed to the coordinate system of the
    raster. Points outside all tiles and pixels with the no-data value of the file get ``nodata``. Needs
    rasterio (``pysgras[geo]``).
    """
    import rasterio
    from pyproj import Transformer

    lon = np.asarray(lon, dtype="float64")
    lat = np.asarray(lat, dtype="float64")
    out = np.full(lon.shape, nodata, dtype="float64")
    paths = [paths] if isinstance(paths, (str, Path)) else list(paths)
    todo = np.isfinite(lon) & np.isfinite(lat)
    for p in paths:
        if not todo.any():
            break
        with rasterio.open(p) as src:
            if src.crs and src.crs.to_epsg() != 4326:
                tr = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                x, y = tr.transform(lon, lat)
            else:
                x, y = lon, lat
            b = src.bounds
            inside = todo & (x >= b.left) & (x < b.right) & (y > b.bottom) & (y <= b.top)
            if not inside.any():
                continue
            idx = np.nonzero(inside)[0]
            rows, cols = rasterio.transform.rowcol(src.transform, x[idx], y[idx])
            rows, cols = np.asarray(rows), np.asarray(cols)
            bh, bw = src.block_shapes[band - 1]
            brow, bcol = rows // bh, cols // bw
            keys = brow * (src.width // bw + 1) + bcol
            order = np.argsort(keys, kind="mergesort")
            ks = keys[order]
            starts = np.r_[0, np.nonzero(np.diff(ks))[0] + 1]
            ends = np.r_[starts[1:], len(ks)]
            src_nodata = src.nodata
            for s, e in zip(starts, ends, strict=True):
                sel = order[s:e]
                r0, c0 = int(brow[sel[0]] * bh), int(bcol[sel[0]] * bw)
                win = rasterio.windows.Window(c0, r0, min(bw, src.width - c0), min(bh, src.height - r0))
                block = src.read(band, window=win)
                vals = block[rows[sel] - r0, cols[sel] - c0].astype("float64")
                if src_nodata is not None:
                    vals[vals == src_nodata] = nodata
                out[idx[sel]] = vals
            todo[idx] = False
    return out
