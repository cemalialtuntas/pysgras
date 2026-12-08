<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pysgras-banner-dark.svg">
    <img src="docs/assets/pysgras-banner-light.svg" alt="PySGRAS: Python Spaceborne GNSS-R Analysis Software" width="640">
  </picture>
</p>

# PySGRAS

**PySGRAS** (Python Spaceborne GNSS-R Analysis Software) is a Python package for spaceborne GNSS
reflectometry (GNSS-R) data. It reads the products from the data server or from local files, screens them with
the quality flags, puts the specular points on the EASE-Grid 2.0, compares them with reference data and draws
maps. The first supported mission is ESA HydroGNSS; the core does not depend on the mission, so other missions
can be added.

- Level 1: 1 Hz specular points, 25 Hz coherent channel, delay-Doppler maps, calibration files.
- Level 2 and Level 3: soil moisture, freeze and thaw, surface inundation, forest biomass, wind speed.
- Remote reading in place over SFTP with a track index, so only the tracks that cross an area are transferred.
- Variable maps selected by the processor version of each file.
- Quality presets, gridding, Level 2 joined to Level 1, region time series, matching with SMAP, USCRN and
  ERA5-Land, coverage and revisit time, maps and plots.
- A command line program for the data steps and a Python API for the analysis.

## Installation

```bash
pip install "pysgras[all]"        # the package with plots, polygon areas and reference data access
pip install pysgras               # the core only
```

Python 3.10 or later on Windows, Linux or macOS. The development version is installed from this repository with
`pip install "pysgras[all] @ git+https://github.com/cemalialtuntas/pysgras.git"`.

## Quick start without an account

```bash
pysgras sample                    # installs the synthetic sample data into data/sample
```

The five notebooks in `examples/` run on the sample data: 01 quick start, 02 server access and extraction, 03
delay-Doppler maps, 04 quality screening and gridding, 05 soil-moisture maps. The synthetic sample holds
invented values (doi:10.5281/zenodo.24955540); a sample with HydroGNSS extracts is available on request to users
who accept the ESA terms (doi:10.5281/zenodo.24956054, see the User Manual).

```python
import pysgras
from pysgras.filters import quality
from pysgras.grid import aggregate

sp = pysgras.read_points(pysgras.sample.path() / "points_l1_lhcp")
good = quality.apply(sp, "default")
cells = aggregate(good, "ease2-25km", value="reflectivity", stats=("count", "median"))
```

## With a HydroGNSS account

Copy `pysgras.example.toml` to `pysgras.toml` and fill in the account of the HydroGNSS server
(<https://www.hydrognss.org>), or set `PYSGRAS_SFTP_USER` and `PYSGRAS_SFTP_PASSWORD`.

```bash
pysgras config                                   # the settings in use, passwords masked
pysgras index --update                           # track index up to today
pysgras passes --aoi=112,-44,154,-10 --start 2026-10-01 --end 2026-10-31
pysgras extract --start 2026-10-01 --end 2026-10-31 --aoi=112,-44,154,-10 --out data/points
pysgras extract --product l2-ssm --start 2026-10-01 --end 2026-10-31 --aoi=112,-44,154,-10 --out data/products
pysgras ref smap --aoi=112,-44,154,-10 --start 2026-10-01 --end 2026-10-31 --smap-product SPL3SMP
```

A box that starts with a negative longitude is written with `=`, for example `--aoi=-103,33.5,-94.5,40`.

## Documentation

The User Manual (<https://cemalialtuntas.github.io/pysgras/>, also as a PDF with each release) covers the
installation, the sample data, the settings, a guide in the order of the notebooks, every command with its
options, the Python API, the output files and their formats, and help for common problems.

## Package layout

| Module | Purpose |
|---|---|
| `pysgras.access` | granule catalog, SFTP client, remote reading through a block cache, track index, local mirror, resumable manifest |
| `pysgras.missions.hydrognss` | readers for Level 1 points, the coherent channel, delay-Doppler maps, calibration files, Level 2 and Level 3 products; flags; variable maps by processor version |
| `pysgras.pipeline` | resumable extraction of Level 1 tables and Level 2 and Level 3 products for a period and an area |
| `pysgras.filters` | areas (box, name, GeoJSON polygon), Level 1 and Level 2 quality presets |
| `pysgras.grid` | EASE-Grid 2.0, statistics per cell, gap filling for maps |
| `pysgras.analysis` | Level 2 joined to Level 1, cell values, region time series, matching with reference data, agreement metrics, coverage, revisit |
| `pysgras.reference` | SMAP Level 3 soil moisture, USCRN stations and ERA5-Land rainfall for a box and period |
| `pysgras.plot` | ground tracks, delay-Doppler maps, maps with a common colour bar |
| `pysgras.sample`, `pysgras.testing` | the sample data sets; generated product files for tests and examples |
| `pysgras.ancillary` | land cover and terrain at the specular points (experimental) |

## Data policy

No HydroGNSS data are stored in this repository. HydroGNSS is an ESA Scout mission; the satellites were designed
and built and are operated by Surrey Satellite Technology Ltd (SSTL), which distributes the data to registered
users. HydroGNSS data are owned by ESA; results made from them carry the line "Data provided by the European Space Agency (ESA)". The sample with
HydroGNSS extracts is installed only after the ESA terms are accepted.

## Citation and license

A paper that describes PySGRAS has been submitted to *GPS Solutions* (GPS Toolbox collection). Until it is
published, please cite PySGRAS as given in `CITATION.cff`. PySGRAS is distributed under the MIT License
(`LICENSE`). Questions and bug reports are welcome as issues of this repository.
