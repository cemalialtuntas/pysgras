"""Terrain attributes at specular points (elevation, slope)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from pysgras.ancillary.raster import sample

__all__ = ["add_terrain", "slope_classes"]


def add_terrain(df: pd.DataFrame, elevation=None, slope=None) -> pd.DataFrame:
    """Sample pre-computed elevation (m) and slope (deg) rasters at specular points."""
    out = df.copy()
    lon, lat = df["sp_lon"].to_numpy(), df["sp_lat"].to_numpy()
    if elevation is not None:
        out["elev_m"] = sample(elevation, lon, lat).astype("float32")
    if slope is not None:
        out["slope_deg"] = sample(slope, lon, lat).astype("float32")
    return out


def slope_classes(slope_deg, edges=(0, 2, 5, 10, 20, 90)) -> pd.Categorical:
    """Slope values in degrees cut into classes; ``edges`` are the class limits, labels like ``2-5``."""
    labels = [f"{a}-{b}" for a, b in zip(edges[:-1], edges[1:], strict=True)]
    return pd.cut(np.asarray(slope_deg), bins=list(edges), labels=labels, include_lowest=True)
