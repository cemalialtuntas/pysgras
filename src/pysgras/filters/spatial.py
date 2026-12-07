"""Area-of-interest (AOI) handling: bounding box plus optional polygon.

The bounding box is used early (inside readers) to skip data cheaply; the
polygon (GeoJSON, requires shapely) gives the exact cut afterwards.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from pysgras.schema import normalize_lon

__all__ = ["AOI", "aoi_mask", "as_bbox", "bbox_mask", "BBOX_PRESETS", "clip", "polygon_mask"]

# Rough bounding boxes for convenience. Exact borders must come from a GeoJSON file.
BBOX_PRESETS: dict[str, tuple[float, float, float, float]] = {
    "turkiye": (25.5, 35.7, 45.0, 42.2),
    "global": (-180.0, -90.0, 180.0, 90.0),
}
"""Rough bounding boxes by name (``turkiye``, ``global``). Exact borders must come from a GeoJSON file."""


@dataclass
class AOI:
    """Area of interest: a bounding box and, optionally, a polygon.

    ``bbox`` is (lon_min, lat_min, lon_max, lat_max) in degrees; a box with lon_min > lon_max crosses
    the 180 degree meridian. ``geometry`` is a shapely geometry in longitude and latitude. Readers use
    the box to skip data early; ``clip`` applies the polygon.
    """

    bbox: tuple[float, float, float, float]  # lon_min, lat_min, lon_max, lat_max
    geometry: object | None = None  # shapely geometry (lon/lat, EPSG:4326)
    name: str = "aoi"

    @classmethod
    def from_bbox(cls, bbox, name: str = "bbox") -> AOI:
        """Area from four numbers: lon_min, lat_min, lon_max, lat_max."""
        return cls(tuple(float(x) for x in bbox), None, name)

    @classmethod
    def from_preset(cls, name: str) -> AOI:
        """Area from a name of ``BBOX_PRESETS`` (rough boxes, e.g. ``turkiye``, ``global``)."""
        return cls(BBOX_PRESETS[name.lower()], None, name.lower())

    @classmethod
    def from_geojson(cls, path: str | Path, name: str | None = None) -> AOI:
        """Area from a GeoJSON file (geometry, feature or feature collection); needs shapely."""
        from shapely.geometry import shape
        from shapely.ops import unary_union

        gj = json.loads(Path(path).read_text(encoding="utf-8"))
        if gj.get("type") == "FeatureCollection":
            geoms = [shape(f["geometry"]) for f in gj["features"] if f.get("geometry")]
        elif gj.get("type") == "Feature":
            geoms = [shape(gj["geometry"])]
        else:
            geoms = [shape(gj)]
        geom = unary_union(geoms)
        return cls(tuple(geom.bounds), geom, name or Path(path).stem)

    @classmethod
    def parse(cls, spec: str) -> AOI:
        """'turkiye' | 'lon_min,lat_min,lon_max,lat_max' | path/to/file.geojson"""
        if spec.lower() in BBOX_PRESETS:
            return cls.from_preset(spec)
        if Path(spec).suffix.lower() in (".geojson", ".json") and Path(spec).is_file():
            return cls.from_geojson(spec)
        parts = [p for p in spec.replace(" ", "").split(",") if p]
        if len(parts) == 4:
            return cls.from_bbox([float(p) for p in parts])
        raise ValueError(f"cannot parse AOI {spec!r}")


def as_bbox(area) -> tuple[float, float, float, float] | None:
    """Bounding box (lon_min, lat_min, lon_max, lat_max) of ``area``.

    ``area`` is None (returned as None), an ``AOI`` (its bounding box; a polygon is not applied
    here, use ``clip`` for the exact cut) or four numbers. Every function with a ``bbox`` argument
    accepts these three forms.
    """
    if area is None:
        return None
    box = getattr(area, "bbox", area)
    try:
        out = tuple(float(v) for v in box)
    except TypeError:
        out = ()
    if len(out) != 4:
        raise ValueError(f"not a bounding box (lon_min, lat_min, lon_max, lat_max): {area!r}")
    return out


def bbox_mask(lat, lon, bbox) -> np.ndarray:
    """True for the points inside the box (lon_min, lat_min, lon_max, lat_max), limits included."""
    lat = np.asarray(lat, dtype="float64")
    lon = normalize_lon(lon)
    lon_min, lat_min, lon_max, lat_max = bbox
    m = (lat >= lat_min) & (lat <= lat_max)
    if lon_min <= lon_max:
        m &= (lon >= lon_min) & (lon <= lon_max)
    else:
        m &= (lon >= lon_min) | (lon <= lon_max)
    return m


def polygon_mask(lat, lon, geometry) -> np.ndarray:
    """True for the points inside a shapely geometry; needs shapely."""
    import shapely

    lat = np.asarray(lat, dtype="float64")
    lon = normalize_lon(lon)
    m = bbox_mask(lat, lon, geometry.bounds)
    if m.any():
        shapely.prepare(geometry)
        idx = np.nonzero(m)[0]
        m[idx] = shapely.contains_xy(geometry, lon[idx], lat[idx])
    return m


def aoi_mask(df: pd.DataFrame, aoi: AOI) -> np.ndarray:
    """True for the rows of a point table inside the area (the polygon if it has one, else the box)."""
    if aoi.geometry is not None:
        return polygon_mask(df["sp_lat"].to_numpy(), df["sp_lon"].to_numpy(), aoi.geometry)
    return bbox_mask(df["sp_lat"].to_numpy(), df["sp_lon"].to_numpy(), aoi.bbox)


def clip(df: pd.DataFrame, aoi: AOI) -> pd.DataFrame:
    """Rows of a point table inside the area, with a new index."""
    return df.loc[aoi_mask(df, aoi)].reset_index(drop=True)
