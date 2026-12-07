# Introduction

PySGRAS (Python Spaceborne GNSS-R Analysis Software) is a Python package for spaceborne GNSS reflectometry
(GNSS-R) data. It reads the products from the data server or from local files, screens them with the quality
flags, puts the specular points on a global grid, compares them with reference data and draws maps. The first
supported mission is the ESA HydroGNSS mission with its two satellites HydroGNSS-1 and HydroGNSS-2. The core of
the package does not depend on the mission, so other missions can be added later.

PySGRAS has a command line program (`pysgras`) for the data access and extraction steps and a Python API for
the analysis. Five example notebooks show both. They run on a sample data set that is installed with one
command and needs no account.

## What PySGRAS does

| Task | What the package offers |
|------------|------------------------------------------------------------|
| Access | Lists the HydroGNSS server folders and files. Reads the large Level 1 metadata files in place over SFTP, so that only the tracks inside an area of interest are transferred. A local track index tells which granules and tracks cross an area. Small products are kept in a local mirror. |
| Level 1 | Reads the 1 Hz specular-point data into one table with a fixed set of columns, the 25 Hz coherent channel, the delay-Doppler maps (DDMs) with their power scaling, and the direct-signal and blackbody calibration files. |
| Level 2 and Level 3 | Reads the five Level 2 products (soil moisture, freeze and thaw, surface inundation, forest biomass, wind speed) and the three Level 3 products (soil moisture, freeze and thaw, forest biomass). Flags are decoded into named columns. |
| Versions | The variable names of every product are kept in maps selected by the processor version of the file, so a new product version needs a new map and no change of code. |
| Quality | Flag masks, presets for Level 1 and Level 2 data, and an antenna-gain screen. |
| Gridding | EASE-Grid 2.0 at 36, 25, 9, 3 and 1 km, statistics per cell and filling of small gaps for display. |
| Analysis | Joins Level 2 rows to Level 1 points, time series of a region, matching with reference data (SMAP Level 3 soil moisture, USCRN stations, ERA5-Land rainfall), difference of two periods, coverage and revisit time. |
| Plots | Ground tracks, delay-Doppler maps and maps with a common colour bar. |
| Storage | Parquet tables partitioned by mission, satellite, year and month, with the version of the table format in the file metadata. Every run can be resumed. |

## What you need

- Python 3.10 or later on Windows, Linux or macOS ([Installation](installation.md)).
- For the examples, the sample data set ([Sample data](sample-data.md)). No account is needed.
- For the HydroGNSS server, a registered user account of the mission (<https://www.hydrognss.org>) and an
  outgoing connection to port 2222 ([Configuration](configuration.md)).
- For the reference data, free accounts of NASA Earthdata (SMAP) and of the Copernicus Climate Data Store
  (ERA5-Land). The USCRN station data need no account.

## How this manual is organized

**Getting started** covers the installation, the sample data, the settings and an overview of the workflow.
**Guide** follows the five example notebooks from the basics upward: quick start, server access and
extraction, delay-Doppler maps, quality screening and gridding, soil-moisture maps and reference data. Each
chapter explains the steps and options of its notebook in more detail than the notebook itself.
**Reference** lists every command with its options, the Python API generated from the docstrings, the
output files, the table format, notes on the HydroGNSS products, measurements of the remote reading, help
for common problems and the changes of each version.

Commands are written for a terminal in the folder where the data should go. Python examples use the short
import paths, for example `from pysgras.grid import aggregate`.

## Citation, data credits and license

Please cite PySGRAS with the reference given in `CITATION.cff` of the repository. The code is kept on GitHub,
each release is published on PyPI, and the sample data sets are archived on Zenodo.

HydroGNSS is a Scout mission of the European Space Agency (ESA). Surrey Satellite Technology Ltd (SSTL) designed
and built the two satellites, operates them and distributes the data to registered users. HydroGNSS data are
owned by ESA, and figures and results made from HydroGNSS products should carry the line "Data provided by the European Space Agency (ESA)". The SMAP soil moisture of
the examples has its own citation, given in [Sample data](sample-data.md).

PySGRAS is distributed under the MIT License. Author and contact: Cemali Altuntas, Department of Geomatic
Engineering, Yildiz Technical University, Istanbul, Türkiye, <cemali@yildiz.edu.tr>. Questions and bug
reports are welcome as issues of the repository (<https://github.com/cemalialtuntas/pysgras>).
