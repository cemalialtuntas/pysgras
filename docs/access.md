# Server access and extraction

Notebook: `examples/02_access_and_extraction.ipynb`. Steps 2, 3, 5 and 6 need a HydroGNSS account and the
server; the notebook keeps the outputs of a run with an account, so it can be read without one. Steps 4, 7 and
8 run on local files. The numbers of this chapter come from that run: the box of the sample data over Australia
on 17 October 2026.

HydroGNSS products are distributed to registered users by SFTP. One Level 1 granule (six hours of one
satellite) has about 2 GB, most of it delay-Doppler maps and coherent-channel samples. One day of both
satellites is 18.6 GB, of which the metadata files with the specular points are 3.6 GB. PySGRAS reads only what
an area needs, in place on the server, and stores the result as compact Parquet tables.

| Step | Command | Python |
|------------------------------------|---------------------------------|------------------------------------------------------------|
| settings | `pysgras config` | `pysgras.config.load_settings` |
| folders and files on the server | `pysgras ls`, `pysgras inventory` | `pysgras.access.SFTPClient`, `granules_between`, `find_file` |
| structure of one file | `pysgras inspect` | `pysgras.missions.hydrognss.describe_h5` |
| tracks that cross an area | `pysgras index`, `pysgras passes` | `pysgras.access.trackindex` |
| Level 1 points of an area and period | `pysgras extract` | `pysgras.pipeline.run_extract` |
| Level 2 and Level 3 products | `pysgras extract --product` | `pysgras.pipeline.run_product_extract` |
| Level 2 columns on Level 1 points | `pysgras join` | `pysgras.analysis.join_l2` |
| read the tables back | | `pysgras.read_points`, `pysgras.read_table` |

The settings are described in [Configuration](configuration.md).

## Folders and files on the server

The server has one folder per satellite (`HydroGNSS-1`, `HydroGNSS-2`) with one subfolder per product level,
and a folder `L3Products`. Below the product folder the granules are stored by month, day and centre hour:
`HydroGNSS-1/L1A_L1B/2026-10/17/H00/`. A Level 1 granule folder holds 12 files:

| Kind (`--kind`) | File | Size of one granule |
|---------------------------------------------|----------------------------------------------------------|-------------------|
| `l1_metadata` | `metadata_L1_merged.nc`, the specular points of all tracks | 430 to 480 MB |
| `ddm` | `DDMs.nc`, the delay-Doppler maps | 370 to 560 MB |
| `coherent` | the coherent-channel samples | most of the rest |
| `direct_l1`, `direct_l5`, `blackbody`, `bb_*` | direct-signal and blackbody calibration files | small |

The Level 2 products have their own folders (`L2OP-SSM`, `L2OP-FT`, `L2OP-SI`, `L2OP-FB`, `L2OP-SWS`), with one
small file per granule; one day of L2 soil moisture is about 100 MB.

```bash
pysgras ls HydroGNSS-1                                         # the folders of one satellite
pysgras inventory --start 2026-10-17 --end 2026-10-17          # Level 1 granules and file sizes
pysgras inventory --start 2026-10-17 --end 2026-10-17 --product l2-ssm
pysgras get --date 2026-10-17 --hour 0 --sat 1 --kind ddm      # one whole file into data/raw
```

`--sat 1 2` selects satellites (both by default). `pysgras get` downloads one file without processing it, into
the layout of the local mirror ([Local mirror and offline use](mirror.md)).

## Looking inside a remote file

![Reading a remote file through the block cache](assets/manual/remote-reading.svg)

```bash
pysgras inspect --date 2026-10-17 --hour 0 --sat 1             # remote, nothing downloaded
pysgras inspect data/raw/HG1_L1_20261017_H00/metadata_L1_merged.nc
```

PySGRAS opens a remote file as a Python file object through a block cache (`pysgras.access.BlockCacheFile`).
The HDF5 library makes many small reads; the cache serves them from blocks of 128 KiB (`--block-kb`) that are
fetched with a few large, pipelined SFTP requests of 64 KiB (`--request-kb`). The structure of a metadata file
of more than 400 MB is listed after reading less than a tenth of it. The point and map readers use the same
mechanism.

## The track index

A Level 1 granule holds 120 to 270 tracks from all over the globe. Before an extraction PySGRAS needs to know
which of them cross the area. The track index keeps a coarse path of every track, about 100 KB per granule, in
`data/index`. With it, a granule that does not cross the area is skipped without a server request, and only
the crossing tracks of the others are read.

```bash
pysgras index --start 2026-06-01 --end 2026-11-30    # build once for a period (server)
pysgras index --update                               # add the new days (server)
pysgras index --status                               # what the index holds (local)
pysgras passes --aoi=112,-44,154,-10 --start 2026-10-17 --end 2026-10-17    # local
```

In the example, 4 of the 8 granules of the day may cross the box, with 56 tracks. Building, updating and
scheduling the index are described in [Track index and passes](track-index.md).

## Areas of interest

Every command with `--aoi` and every function with an `aoi` or `bbox` argument takes the area in one of three
forms:

| Form | Example | Note |
|------------|-----------------------|------------------------------------------------------------|
| box | `--aoi=112,-44,154,-10` | longitude and latitude of the south-west and north-east corners; a box with the first longitude larger than the second crosses the 180 degree meridian |
| name | `--aoi turkiye` | rough boxes of `pysgras.filters.BBOX_PRESETS` (`turkiye`, `global`) |
| polygon | `--aoi region.geojson` | a GeoJSON geometry, feature or feature collection; the points are cut to the polygon exactly (needs the `geo` part) |

A box that starts with a negative longitude must be written with `=` (`--aoi=-103,33.5,-94.5,40`), because the
command line would otherwise read `-103` as an option. In Python, `AOI.from_bbox`, `AOI.from_preset` and
`AOI.from_geojson` make the same areas, and functions with a `bbox` argument also take an `AOI`.

## Extracting Level 1 points

![Steps of a Level 1 extraction](assets/manual/extraction.svg)

```bash
pysgras extract --start 2026-10-17 --end 2026-10-17 --aoi=112,-44,154,-10 --out data/points
```

```python
from pysgras.config import load_settings
from pysgras.filters import AOI
from pysgras.pipeline import run_extract

settings = load_settings()
counts = run_extract("2026-10-17", "2026-10-17", AOI.from_bbox((112, -44, 154, -10)), "data/points",
                     sats=(1, 2), settings=settings)
```

`run_extract` processes the granules of a period in parallel, one SFTP session per worker (`--workers`, default
4). For each granule it reads the crossing tracks in place, keeps the points inside the area, converts them to
the point table and writes one Parquet file per granule into folders by mission, satellite, year and month.
In the example, the 8 granules of the day gave 45 986 points after reading 128 MB from the server; the four
granules without a crossing track cost about 2 MB each and were marked `empty`.

| Option | Meaning |
|-----------------------------------------|------------------------------------------------------------|
| `--mode remote` | default: read in place on the server; granules in the local mirror are read from disk |
| `--mode download` | download each metadata file first, read it, delete it (`--keep-raw` keeps it) |
| `--mode local` | read only mirrored granules, never connect; the others are left for a later run |
| `--table coherent` | the 25 Hz coherent-channel samples instead of the 1 Hz points (`--channels` selects front ends) |
| `--sat 1 2` | satellites |
| `--no-index` | do not use or update the track index |
| `--no-mirror` | read the server even for mirrored granules |
| `--workers`, `--block-kb`, `--request-kb` | parallel sessions, cache block size, size of one SFTP request |

### Resuming a run

Each output folder has a manifest, `_manifest.sqlite`, with one row per granule: its status (`done`, `empty`,
`missing`, `failed`), the number of points, the bytes read, the time and a message. A second call with the same
arguments finds every granule in the manifest and does nothing. A run that stops (network, power) therefore
continues where it stopped when it is started again, and failed granules are tried again.

### How long it takes

The time is set by the server more than by the computer. A granule that crosses the area took 56 to 74 s in the
example, with four in parallel. The transfer rate of the server changes from day to day (0.27 to 3.75 MB/s were
measured), so the same extraction can take very different times. The track index and the in-place reading
reduce the amount of data read; they do not make a single transfer faster. Measurements of the remote reading
are given in [Benchmarks](benchmarks.md).

## Extracting Level 2 and Level 3 products

```bash
pysgras extract --product l2-ssm --start 2026-10-17 --end 2026-10-17 --aoi=112,-44,154,-10 --out data/products
```

Level 2 and Level 3 files are small, so they are copied into the local mirror once and read from disk; a second
extraction of the same files needs no server. The track index also serves these products: a Level 2 granule
whose Level 1 tracks do not cross the area is not downloaded. Rows without a retrieval are dropped
(`--keep-empty` keeps them). The output is one table per product, for example `data/products/l2_ssm`. The
products, their columns, options and quality presets are described in [Level 2 and Level 3
products](l2-l3.md).

## Joining Level 2 to Level 1

Level 2 rows carry the granule, track and time of the Level 1 point they come from, so the product columns can
be added to the Level 1 rows of the same specular point.

```bash
pysgras join --l1 data/points --l2 ssm=data/products/l2_ssm --signal L1 --pol LHCP --out joined.parquet
```

```python
from pysgras.analysis import join_l2

joined = join_l2(l1, l2, prefix="l2_", tolerance=None)
```

It is a left join: every Level 1 row is kept, and the matched ones get the product columns with the prefix,
the distance between the two positions (`<prefix>dist_km`) and `<prefix>matched`. `tolerance="0.5s"` matches the
nearest time instead of equal times. In the example, 2 350 of the 12 560 L1 LHCP rows of the day had a soil
moisture retrieval.

## Reading the tables back

```python
import pysgras

sp = pysgras.read_points("data/points")
l5 = pysgras.read_points("data/points", sat_id="HG2", signal="L5", start="2026-10-17 00:00", end="2026-10-17 12:00")
l2 = pysgras.read_table("data/products/l2_ssm")
```

The filters are applied while reading, so only the matching files and row groups are read. The extracted day of
the example has exactly the rows of the same day in the sample data, which was extracted with the same function.
The layout of the output folders is described in [Outputs](outputs.md).
