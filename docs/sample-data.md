# Sample data

The example notebooks run on a small sample data set. It is installed with one command and needs no
HydroGNSS account. There are two archives with the same folders, file names and columns, so every notebook
runs on either of them.

| | Synthetic archive | Archive with HydroGNSS extracts |
|------------|------------------------------|------------------------------|
| Content | invented Level 1 and Level 2 values written by `pysgras.testing`, and real SMAP data | extracts of HydroGNSS products, and real SMAP data |
| File | `pysgras-sample-v1.zip`, 19.7 MB | `pysgras-sample-hydrognss-v1.zip`, 69.4 MB |
| Installed folder | `data/sample`, 27 MB | `data/sample-real`, 91 MB |
| Access | public record on Zenodo, installed by `pysgras sample` | restricted record on Zenodo: access is given to users who accept the ESA terms |
| Figures | marked "synthetic sample data" in the lower right corner | the figures of the PySGRAS paper |

The synthetic archive is there so that everybody can run the examples and try the package. Its values come
from a simple model with round numbers (`tools/make_synthetic_sample.py`, fixed seed). They are not
measurements and say nothing about the Earth or the instrument. The coasts and lakes of the model are those
of Natural Earth (public domain). HydroGNSS data are owned by ESA and distributed by SSTL to registered users.
They may be passed on only to users who accept the ESA terms of use, which is why the archive with HydroGNSS extracts is installed only after that
acceptance (below).

## Content

Both archives cover the same box over Australia, 112 E to 154 E and 44 S to 10 S, in October 2026.

| Folder | Content | Rows, synthetic | Rows, HydroGNSS |
|------------------|--------------------------------------------------|------------|------------|
| `points/` | Level 1 points of 17 October 2026, both satellites, all signals and polarizations | 32 424 | 45 986 |
| `points_l1_lhcp/` | Level 1 points of October 2026, GPS L1 LHCP only | 238 127 | 316 640 |
| `products/l2_ssm/` | Level 2 surface soil moisture of October 2026 | 37 674 | 71 213 |
| `reference/smap/` | SMAP Level 3 soil moisture (SPL3SMP, 36 km) of October 2026; real data in both archives | | |
| `ddm/` | delay-Doppler maps of three specular points: open ocean, inland water, dry land | | |
| `raw/HG1_L1_20261017_H00/` | one Level 1 granule as raw files: `metadata_L1_merged.nc` and `DDMs.nc`, reduced to the tracks of the box and the maps of track 149 | | |

The tables are Parquet files as written by `pysgras extract`, so they are read with the same functions as
tables extracted from the server. Each archive also holds `MANIFEST.json` (kind, version and SHA-256 sum of
every file), `README.md` and `NOTICE.txt`. The archive with HydroGNSS extracts adds `GRANULES.txt` (the source
granules) and `ESA_TERMS.pdf`.

## Install

```bash
pysgras sample                      # download, check and unpack the synthetic archive into data/sample
pysgras sample --from FILE.zip      # the same from a local copy of an archive
pysgras sample --info               # where the installed sample is, its kind, version and content
```

`pysgras sample` downloads the synthetic archive from its Zenodo record
([doi:10.5281/zenodo.24955540](https://doi.org/10.5281/zenodo.24955540)) and checks it against the SHA-256 sum
stored in the package. `--dest FOLDER` installs into another folder and `--force` installs again over a complete sample.
An archive is checked before it is unpacked: a downloaded file against its SHA-256 sum, and every entry
against the folder it is unpacked into. After unpacking every file is compared with the manifest.

### Archive with HydroGNSS extracts

This archive is kept in a restricted Zenodo record
([doi:10.5281/zenodo.24956054](https://doi.org/10.5281/zenodo.24956054)). Access is requested on the record page
by users with a Zenodo account, with the statement that the ESA terms are accepted. After the download the
archive is installed with

```bash
pysgras sample --from pysgras-sample-hydrognss-v1.zip --accept-esa-terms
```

`--accept-esa-terms` states that you have read and accept the "Terms and Conditions for the use of ESA Data"
(<https://earth.esa.int/eogateway/documents/20142/1564626/Terms-and-Conditions-for-the-use-of-ESA-Data.pdf>).
Without the option the command asks the question in the terminal, and no answer counts as no. When the terms
are not accepted nothing is written and the command ends with exit code 3. The acceptance is noted with its
date in `ESA_TERMS_ACCEPTED.txt` of the installed folder. Nothing is sent anywhere.

The archive is installed into `data/sample-real`. Results and figures made from it carry the line
"Data provided by the European Space Agency (ESA)", and the data may not be passed on.

## Use in Python

```python
import pysgras

SAMPLE = pysgras.sample.path()        # folder of the installed sample
print(pysgras.sample.notice())        # one sentence on what the sample holds
points = pysgras.read_points(SAMPLE / "points")
```

`path()` looks in this order: the folder in the environment variable `PYSGRAS_SAMPLE`, then `data/sample-real`
and `data/sample` in the working folder and in each folder above it. With both archives installed the one
with HydroGNSS extracts is returned. `path(kind="synthetic")` or `path(kind="real")` asks for one of them.
When no sample is found, `path()` raises `FileNotFoundError` with the command that installs it.

| Function | Result |
|--------------|----------------------------------------|
| `kind()` | `"synthetic"` or `"real"` |
| `notice()` | one sentence on the content and its conditions, printed by every notebook |
| `mark(fig)` | writes "synthetic sample data" into a matplotlib figure when the sample is synthetic, and nothing otherwise |
| `info()` | folder, kind, version, number of files and size per folder |
| `install(source, accept_terms=...)` | the installation step of `pysgras sample` |

`mark(fig)` is called before each figure of the notebooks is saved, so that a figure made from invented values
says so itself.

## SMAP data

Both archives hold the same cut of SMAP Level 3 soil moisture, which NASA shares without restriction. Please
cite it as given on its landing page (<https://nsidc.org/data/spl3smp/versions/9>): O'Neill, P. E., Chan, S.,
Njoku, E. G., Jackson, T., Bindlish, R. & Chaubell, J. (2023). SMAP L3 Radiometer Global Daily 36 km
EASE-Grid Soil Moisture. (SPL3SMP, Version 9). [Data Set]. Boulder, Colorado USA. NASA National Snow and Ice
Data Center Distributed Active Archive Center. <https://doi.org/10.5067/4XXOGX0OOW1S>.

## Your own data in the same layout

Account holders make the same tables from HydroGNSS products with the commands of notebook 02 (chapter
[Server access and extraction](access.md)). `pysgras.sample.pack(folder, out, kind=...)` writes a manifest
and packs a folder into a zip of this layout.
