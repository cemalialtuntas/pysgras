# Installation

## Requirements

- Python 3.10, 3.11 or 3.12. The tests run on Linux with Python 3.10 and 3.12 and on Windows with Python 3.12.
- Windows, Linux or macOS. Nothing in the package is specific to one system.
- About 30 MB of disk space for the synthetic sample data and about 95 MB for the sample with HydroGNSS
  extracts. Extracted tables grow with area and time. Over Australia (42 by 34 degrees) one month of GPS L1
  LHCP points is about 35 MB of Parquet, and one day of all signals and polarizations about 4 MB.

The core installation brings numpy, pandas, pyarrow, netCDF4, h5py, pyproj, paramiko, PyYAML and xarray.
Plots, polygon areas, raster data and the reference data sources need optional parts (below).

## Install with pip

PySGRAS is installed from the Python Package Index (PyPI). `[all]` adds every optional part.

```bash
pip install "pysgras[all]"
```

A virtual environment keeps the package and its dependencies apart from other Python work:

=== "Windows (PowerShell)"

    ```powershell
    py -3.12 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    pip install "pysgras[all]"
    ```

=== "Linux and macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install --upgrade pip
    pip install "pysgras[all]"
    ```

The development version, with the changes since the last release, is installed from the repository:
`pip install "pysgras[all] @ git+https://github.com/cemalialtuntas/pysgras.git"`.

The example notebooks are not part of the installed package. They are in the folder `examples/` of the
repository: download them from GitHub, or install from a copy of the repository as below.

## Install from a copy of the repository

This way also gives the example notebooks, the tests and the tools that build the sample data and this
manual. `-e` installs the package in editable mode, so changes of the source take effect without a new
installation.

```bash
git clone https://github.com/cemalialtuntas/pysgras.git
cd pysgras
pip install -e ".[all,dev]"
pytest
```

With conda, `environment.yml` creates an environment with all dependencies and the package in editable mode:

```bash
conda env create -f environment.yml
conda activate pysgras
```

## Optional parts

| Part | Packages | Needed for |
|------------|--------------------|----------------------------------------|
| `plot` | matplotlib, cartopy | every plot function; cartopy draws the coast lines of the maps (without it, maps have plain longitude and latitude axes) |
| `geo` | shapely, rasterio | areas given as polygons (exact cut of the points), land cover and terrain from raster files (`pysgras.ancillary`, experimental) |
| `reference` | earthaccess, cdsapi | download of SMAP Level 3 (NASA Earthdata) and ERA5-Land (Copernicus Climate Data Store) |
| `all` | all of the above | the examples and the full package |
| `dev` | pytest, pytest-cov, ruff, nbformat, nbconvert, ipykernel and the packages of `geo` and `plot` | tests and development |
| `docs` | MkDocs, Material for MkDocs, mkdocstrings | building this manual |

Several parts are combined with commas, for example `pip install "pysgras[plot,geo]"`. The reference
data functions name the part to install when it is missing.

## Check the installation

```bash
pysgras --version          # prints the version of the package
pysgras sample             # installs the synthetic sample data into data/sample
pysgras sample --info      # where the sample is and what it holds
```

Then open `examples/01_quick_start.ipynb` in Jupyter or in an editor with notebook support and run all
cells. The notebook finds the sample data by itself. On a computer without internet access set the
environment variable `PYSGRAS_BASEMAP=0` before starting the notebook, so that the maps are drawn without the
cartopy coast lines, which cartopy downloads on first use.

## Update and removal

`pip install --upgrade "pysgras[all]"` installs the newest release, `pip install --upgrade -e ".[all,dev]"` after `git pull` does the same for a copy of the repository.
`pip uninstall pysgras` removes the package. Data folders (`data/`), settings (`pysgras.toml`) and outputs are
never touched by these commands.
