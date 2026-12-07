"""Ancillary rasters sampled at the specular points: land cover and terrain (needs ``pysgras[geo]``).

Experimental: tested on generated rasters only, not yet on real land-cover and terrain tiles.
"""

from pysgras.ancillary.dem import add_terrain, slope_classes
from pysgras.ancillary.landcover import add_cci_labels, add_landcover, add_snow_ice_labels

__all__ = ["add_cci_labels", "add_landcover", "add_snow_ice_labels", "add_terrain", "slope_classes"]
