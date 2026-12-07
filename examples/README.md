# PySGRAS examples

Five notebooks from the basics upward. They run on the sample data set without an account.

| Notebook | Content | State |
|---|---|---|
| `01_quick_start.ipynb` | the point table and its columns, ground tracks of one day over Australia coloured by reflectivity, one track from the land to the sea, the same granule read from a reduced raw file, delay-Doppler maps along the track | ready |
| `02_access_and_extraction.ipynb` | settings, server layout and inventory, a look inside a remote file, track index, extraction of L1 points and L2 soil moisture for an area and a day, join, reading back with filters (server steps need an account and are skipped without one; stored outputs from a run with an account) | ready |
| `03_ddm.ipynb` | delay-Doppler maps of open ocean, inland water and dry land, delay waveforms, reading maps from the server | ready |
| `04_quality_and_gridding.ipynb` | quality flags and presets, antenna gain, EASE-Grid 2.0 cell values and month map, coverage and revisit | ready |
| `05_soil_moisture_maps.ipynb` | month maps over Australia: HydroGNSS L2 soil moisture and SMAP L3, gap filling for the display | ready |

Requirements: `pip install -e ".[all,dev]"` and the sample data: `pysgras sample` installs it into `data/sample`
(git-ignored), and the notebooks find it with `pysgras.sample.path()`. Until the archive is public, install it
from a local zip (`pysgras sample --from FILE.zip`) or build the folder with `tools/make_sample.py` and
`tools/make_sample_raw.py`; `tools/make_sample_zip.py` packs it. Figures go to
`data/examples/figures`. Set `PYSGRAS_BASEMAP=0` to draw the maps without the cartopy base map (offline).
