"""Land-cover classes at specular points.

HydroGNSS L1 already provides an ESA CCI Land Cover code per specular point
(``land_type``); ``add_cci_labels`` turns it into names and broad groups, and
``add_snow_ice_labels`` names the NSIDC ``snow_ice`` codes.
External rasters (e.g. ESA WorldCover) can be sampled with ``add_landcover``.
The reflection footprint is kilometre scale while WorldCover is 10 m, so a
pre-aggregated raster (dominant class, e.g. 1 km) is recommended there.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pysgras.ancillary.raster import sample

__all__ = ["add_cci_labels", "add_landcover", "add_snow_ice_labels", "CCI_LC_CLASSES", "CCI_LC_GROUPS",
           "SNOW_ICE_CODES", "WORLDCOVER_CLASSES"]

WORLDCOVER_CLASSES: dict[int, str] = {
    10: "Tree cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare / sparse vegetation",
    70: "Snow and ice",
    80: "Permanent water bodies",
    90: "Herbaceous wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}


# ESA CCI Land Cover legend (LCCS). HydroGNSS L1 `LandType` carries these codes.
CCI_LC_CLASSES: dict[int, str] = {
    0: "No data",
    10: "Cropland, rainfed", 11: "Cropland, rainfed, herbaceous", 12: "Cropland, rainfed, tree/shrub",
    20: "Cropland, irrigated or post-flooding",
    30: "Mosaic cropland / natural vegetation", 40: "Mosaic natural vegetation / cropland",
    50: "Tree cover, broadleaved, evergreen",
    60: "Tree cover, broadleaved, deciduous", 61: "Tree cover, broadleaved, deciduous, closed",
    62: "Tree cover, broadleaved, deciduous, open",
    70: "Tree cover, needleleaved, evergreen", 71: "Tree cover, needleleaved, evergreen, closed",
    72: "Tree cover, needleleaved, evergreen, open",
    80: "Tree cover, needleleaved, deciduous", 81: "Tree cover, needleleaved, deciduous, closed",
    82: "Tree cover, needleleaved, deciduous, open",
    90: "Tree cover, mixed leaf type",
    100: "Mosaic tree and shrub / herbaceous", 110: "Mosaic herbaceous / tree and shrub",
    120: "Shrubland", 121: "Shrubland, evergreen", 122: "Shrubland, deciduous",
    130: "Grassland", 140: "Lichens and mosses",
    150: "Sparse vegetation", 151: "Sparse tree", 152: "Sparse shrub", 153: "Sparse herbaceous",
    160: "Tree cover, flooded, fresh/brackish water", 170: "Tree cover, flooded, saline water",
    180: "Shrub or herbaceous cover, flooded",
    190: "Urban areas",
    200: "Bare areas", 201: "Bare areas, consolidated", 202: "Bare areas, unconsolidated",
    210: "Water bodies", 220: "Permanent snow and ice",
}

# Broad groups for analysis
CCI_LC_GROUPS: dict[str, tuple[int, ...]] = {
    "Cropland": (10, 11, 12, 20, 30),
    "Forest": (50, 60, 61, 62, 70, 71, 72, 80, 81, 82, 90),
    "Mosaic / shrub / grass": (40, 100, 110, 120, 121, 122, 130, 140),
    "Sparse / bare": (150, 151, 152, 153, 200, 201, 202),
    "Wetland": (160, 170, 180),
    "Urban": (190,),
    "Water": (210,),
    "Snow / ice": (220,),
}
_CODE_TO_GROUP = {c: g for g, codes in CCI_LC_GROUPS.items() for c in codes}


def add_cci_labels(df: pd.DataFrame, column: str = "land_type") -> pd.DataFrame:
    """Add class name and broad group for ESA CCI LC codes (e.g. HydroGNSS ``land_type``)."""
    out = df.copy()
    codes = pd.to_numeric(out[column], errors="coerce").fillna(-1).astype(int)
    out[f"{column}_name"] = pd.Categorical(codes.map(lambda c: CCI_LC_CLASSES.get(c, "unknown")))
    out[f"{column}_group"] = pd.Categorical(codes.map(lambda c: _CODE_TO_GROUP.get(c, "other")),
                                            categories=[*CCI_LC_GROUPS, "other"])
    return out


# HydroGNSS L1b SnowIceCover (NSIDC daily snow and ice), PDGS Product Manual v5 A.4.3.2.
# Code 0 appears over snow-free regions too (e.g. 28 % of Iberia rows in August 2026): treat as unknown.
SNOW_ICE_CODES: dict[int, str] = {
    0: "outside coverage",
    1: "open water",
    2: "land without snow",
    3: "sea or lake ice",
    4: "snow-covered land",
}


def add_snow_ice_labels(df: pd.DataFrame, column: str = "snow_ice") -> pd.DataFrame:
    """Add names for HydroGNSS ``SnowIceCover`` codes (column ``<column>_name``)."""
    out = df.copy()
    codes = pd.to_numeric(out[column], errors="coerce").fillna(-1).astype(int)
    out[f"{column}_name"] = pd.Categorical(codes.map(lambda c: SNOW_ICE_CODES.get(c, "unknown")),
                                           categories=[*SNOW_ICE_CODES.values(), "unknown"])
    return out


def add_landcover(df: pd.DataFrame, raster, column: str = "lc", classes=WORLDCOVER_CLASSES) -> pd.DataFrame:
    """Add the land-cover class of a raster at every specular point.

    ``raster`` is one GeoTIFF or a list of tiles (ESA WorldCover by default). New columns: ``column``
    (class code, -1 outside the tiles) and ``<column>_name`` (class name from ``classes``).
    """
    vals = sample(raster, df["sp_lon"].to_numpy(), df["sp_lat"].to_numpy(), nodata=np.nan)
    out = df.copy()
    code = pd.array(np.where(np.isfinite(vals), vals, -1).astype("int32"))
    out[column] = code
    out[f"{column}_name"] = pd.Categorical([classes.get(int(c), "unknown") for c in code])
    return out
