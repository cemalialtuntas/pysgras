"""Map plots of gridded results and specular point tracks."""

from __future__ import annotations

import numpy as np

from pysgras.filters.spatial import as_bbox
from pysgras.grid.aggregate import to_array
from pysgras.grid.ease2 import get_grid

__all__ = ["grid_map", "map_axes", "map_panels", "points", "shared_colorbar", "tracks"]


def _axes(ax, bbox):
    import matplotlib.pyplot as plt

    if ax is not None:
        return ax, False
    try:
        import cartopy.crs as ccrs
        import cartopy.feature as cfeature

        fig = plt.figure(figsize=(9, 4.5))
        ax = fig.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())
        ax.set_extent([bbox[0], bbox[2], bbox[1], bbox[3]], crs=ccrs.PlateCarree())
        ax.add_feature(cfeature.COASTLINE, linewidth=0.6)
        ax.add_feature(cfeature.BORDERS, linewidth=0.4)
        gl = ax.gridlines(draw_labels=True, linewidth=0.2)
        gl.top_labels = gl.right_labels = False
        return ax, True
    except ImportError:
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.set_xlim(bbox[0], bbox[2])
        ax.set_ylim(bbox[1], bbox[3])
        ax.set_xlabel("Longitude (deg)")
        ax.set_ylabel("Latitude (deg)")
        return ax, False


def _geo(basemap: bool):
    """cartopy modules for a base map, or None (switched off or cartopy not installed)."""
    if not basemap:
        return None
    try:
        import cartopy.crs as ccrs
        import cartopy.feature as cfeature
    except ImportError:
        return None
    return ccrs, cfeature


def _style_map(ax, bbox, geo, states: bool, sea: str | None = None):
    if geo is None:
        ax.set_xlim(bbox[0], bbox[2])
        ax.set_ylim(bbox[1], bbox[3])
        ax.set_aspect(1.0 / np.cos(np.radians((bbox[1] + bbox[3]) / 2.0)))
        ax.set_xlabel("Longitude (deg)")
        ax.set_ylabel("Latitude (deg)")
        ax.grid(True, color="#e7e7e7", linewidth=0.5)
        ax.set_axisbelow(True)
        return ax
    ccrs, cfeature = geo
    ax.set_extent([bbox[0], bbox[2], bbox[1], bbox[3]], crs=ccrs.PlateCarree())
    if sea:
        ax.add_feature(cfeature.OCEAN, facecolor=sea, edgecolor="none", zorder=0)
    ax.add_feature(cfeature.COASTLINE, linewidth=0.6)
    ax.add_feature(cfeature.BORDERS, linewidth=0.5)
    if states:
        ax.add_feature(cfeature.STATES, linewidth=0.4, edgecolor="#666666")
    gl = ax.gridlines(draw_labels=True, linewidth=0.2, color="#c2c2c2")
    gl.top_labels = gl.right_labels = False
    return ax


def map_axes(fig, position, bbox, basemap: bool = True, states: bool = True, sea: str | None = None):
    """One map axis inside an existing figure, for figures that mix maps and other plots.

    ``position``: what ``fig.add_subplot`` takes, e.g. ``gridspec[0, 0]`` or ``121``. Styling as in
    ``map_panels``. ``grid_map``, ``points`` and ``tracks`` accept the axis (``ax=``).
    """
    bbox = as_bbox(bbox)
    geo = _geo(basemap)
    kw = {} if geo is None else {"projection": geo[0].PlateCarree()}
    return _style_map(fig.add_subplot(position, **kw), bbox, geo, states, sea)


def map_panels(bbox, ncols: int = 1, nrows: int = 1, figsize=None, basemap: bool = True,
               states: bool = True, sea: str | None = None):
    """Figure with ``nrows`` x ``ncols`` map axes over a bounding box; returns (fig, list of axes).

    With ``basemap`` and cartopy: Plate Carree axes with coastline, borders and, with ``states``,
    first-level administrative borders (Natural Earth files, downloaded by cartopy at first use).
    ``sea``: a colour that fills the sea behind the data, e.g. a pale blue; None leaves it white.
    Otherwise (``basemap=False``, e.g. offline, or no cartopy): plain longitude/latitude axes with the
    aspect ratio of the mid latitude. ``grid_map``, ``points`` and ``tracks`` accept these axes (``ax=``).
    """
    bbox = as_bbox(bbox)
    import matplotlib.pyplot as plt

    figsize = figsize or (4.6 * ncols, 3.9 * nrows)
    geo = _geo(basemap)
    kw = {} if geo is None else {"subplot_kw": {"projection": geo[0].PlateCarree()}}
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, squeeze=False, constrained_layout=True, **kw)
    for ax in axes.ravel():
        _style_map(ax, bbox, geo, states, sea)
    return fig, list(axes.ravel())


def grid_map(agg, column, bbox, *, grid="ease2-25km", ax=None, cmap="viridis", vmin=None, vmax=None,
             label=None, title=None, colorbar=True):
    """Plot one per-cell column as a map. Cell edges are computed in EASE-2 metres.

    ``colorbar=False`` draws no colour bar: for several maps with the same colour scale, draw them
    with the same ``cmap``, ``vmin`` and ``vmax`` and add one bar with ``shared_colorbar``.
    """
    bbox = as_bbox(bbox)
    g = get_grid(grid)
    arr, (r0, r1, c0, c1) = to_array(agg, column, g, bbox)
    cols = np.arange(c0, c1 + 2)
    rows = np.arange(r0, r1 + 2)
    xe = g.x0 + cols * g.cell_size
    ye = g.y0 - rows * g.cell_size
    from pysgras.grid.ease2 import _inv

    X, Y = np.meshgrid(xe, ye)
    lon, lat = _inv().transform(X, Y)
    ax, is_geo = _axes(ax, bbox)
    kw = {}
    if is_geo or hasattr(ax, "projection"):
        import cartopy.crs as ccrs

        kw["transform"] = ccrs.PlateCarree()
    m = ax.pcolormesh(lon, lat, np.ma.masked_invalid(arr), cmap=cmap, vmin=vmin, vmax=vmax,
                      shading="flat", **kw)
    if colorbar:
        ax.figure.colorbar(m, ax=ax, shrink=0.8, label=label or column)
    if title:
        ax.set_title(title)
    return ax


def shared_colorbar(axes, label=None, **kwargs):
    """One colour bar for several axes that were drawn with the same colour scale.

    For axes of ``grid_map`` or ``pysgras.plot.ddm.ddm_map`` made with ``colorbar=False``. The bar takes
    the colour scale of the last map and is placed beside all ``axes``. ``kwargs`` go to
    ``Figure.colorbar`` (``shrink``, ``pad``, ``extend``, ``location``, ...).
    """
    from matplotlib.collections import QuadMesh

    axes = list(np.ravel(axes))
    meshes = [c for ax in axes for c in ax.collections if isinstance(c, QuadMesh)]
    if not meshes:
        raise ValueError("no map found on the axes: draw the maps first")
    return axes[0].figure.colorbar(meshes[-1], ax=axes, label=label, **kwargs)


def points(ax, lon, lat, labels=None, **style):
    """Markers (e.g. stations) on a map axis of ``map_panels`` or ``grid_map``; optional text labels."""
    kw = {"marker": "^", "s": 46, "color": "#191919", "edgecolor": "#ffffff", "linewidth": 0.9, "zorder": 5}
    kw.update(style)
    extra = {}
    if hasattr(ax, "projection"):
        import cartopy.crs as ccrs

        extra["transform"] = ccrs.PlateCarree()
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    ax.scatter(lon, lat, **kw, **extra)
    if labels is not None:
        x0, x1 = ax.get_xlim()
        dx = 0.012 * abs(x1 - x0)
        for x, y, text in zip(lon, lat, labels, strict=True):
            ax.text(x + dx, y + dx, str(text), fontsize=7, color="#191919", zorder=6, **extra)
    return ax


def tracks(df, bbox, *, color_by="sat_id", ax=None, s=1.0, title=None, cmap="viridis", vmin=None, vmax=None,
           label=None, colorbar=True):
    """Scatter of specular point positions (ground tracks).

    ``color_by`` names a column. A column of classes (satellite, signal, land cover, ...) gives one colour
    and one legend entry per class. A column of float values (reflectivity, SNR, incidence angle, ...)
    colours the points by value with ``cmap`` between ``vmin`` and ``vmax`` and adds a colour bar with
    ``label`` (``colorbar=False``: no bar). ``ax``: an axis of ``map_panels`` or ``map_axes``; without it a
    new map is made.
    """
    bbox = as_bbox(bbox)
    import pandas as pd

    ax, is_geo = _axes(ax, bbox)
    kw = {}
    if is_geo or hasattr(ax, "projection"):
        import cartopy.crs as ccrs

        kw["transform"] = ccrs.PlateCarree()
    if pd.api.types.is_float_dtype(df[color_by]):
        m = ax.scatter(df["sp_lon"], df["sp_lat"], c=df[color_by], s=s, cmap=cmap, vmin=vmin, vmax=vmax,
                       linewidths=0, **kw)
        if colorbar:
            v = df[color_by].to_numpy(dtype=float)
            low = vmin is not None and np.nanmin(v) < vmin
            high = vmax is not None and np.nanmax(v) > vmax
            extend = "both" if low and high else "min" if low else "max" if high else "neither"
            ax.figure.colorbar(m, ax=ax, shrink=0.8, label=label or color_by, extend=extend)
    else:
        for key, sub in df.groupby(color_by, observed=True):
            ax.scatter(sub["sp_lon"], sub["sp_lat"], s=s, label=str(key), **kw)
        ax.legend(markerscale=6, fontsize=8)
    if title:
        ax.set_title(title)
    return ax
