"""Reference data for comparisons with HydroGNSS products.

One module per source, each with ``fetch(bbox, start, end, out, ...)`` (download, cut to the bounding
box, write Parquet under ``<out>/<source>/``) and ``read(path, ...)`` (tidy table with ``date``, ``lat``,
``lon`` and the value columns). A new source needs one module with these two functions and an entry in
``SOURCES``.

| Source | Data | Account |
|---|---|---|
| ``smap`` | SMAP L3 soil moisture (SPL3SMP_E 9 km, SPL3SMP 36 km), NSIDC DAAC | NASA Earthdata Login |
| ``uscrn`` | U.S. Climate Reference Network daily files (soil moisture at 5 depths, rain), NOAA NCEI | none |
| ``era5land`` | ERA5-Land daily total precipitation, Copernicus Climate Data Store | CDS API key |

``smap`` and ``era5land`` need the optional packages: ``pip install "pysgras[reference]"``.
"""

from __future__ import annotations

from importlib import import_module

__all__ = ["fetch", "get_source", "read"]

from pysgras.filters.spatial import as_bbox

SOURCES = ("smap", "uscrn", "era5land")


def get_source(name: str):
    """Module of one reference source (``smap``, ``uscrn``, ``era5land``)."""
    key = name.lower().replace("-", "").replace("_", "")
    if key not in SOURCES:
        raise ValueError(f"unknown reference source {name!r}; choose from {', '.join(SOURCES)}")
    return import_module(f"pysgras.reference.{key}")


def fetch(source: str, bbox, start, end, out, **options) -> dict:
    """Download one source for a bounding box and period. Returns counts."""
    bbox = as_bbox(bbox)
    return get_source(source).fetch(bbox, start, end, out, **options)


def read(source: str, path, **options):
    """Read the table written by ``fetch`` (``path`` = the ``out`` folder of ``fetch``, or the table)."""
    return get_source(source).read(path, **options)
