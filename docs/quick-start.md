# Quick start

Notebook: `examples/01_quick_start.ipynb`. It runs on the sample data and needs no account.

This chapter introduces the main object of the package, the point table, and the first steps with it:
reading it, looking at its columns, drawing the ground tracks and following one track across a coast. The
last section reads the same data from a raw HydroGNSS file.

## Specular points, tracks and granules

A GNSS-R receiver records navigation signals after their reflection from the surface of the Earth. Each
reflection has a specular point, the point on the surface where the signal is reflected. The specular points
of one transmitting satellite seen by one receiver channel form a track on the ground. HydroGNSS gives one set
of values per second and track (1 Hz).

The products are cut into granules of six hours per satellite. A granule is named by its centre hour (00, 06,
12 or 18 UTC) and covers three hours before and after it, so granule `H00` of 17 October starts at 21 UTC on
16 October. Granule names in PySGRAS have the form `HG1_L1_20261017_H00` (satellite, product level, day,
centre hour).

## The point table

PySGRAS reads the Level 1 values into one table with a fixed set of columns, the point table. One row is one
specular point of one signal and polarization at one second. Every other module of the package works on this
table: the quality screening, the gridding, the join with Level 2 products and the plots.

```python
import pysgras

SAMPLE = pysgras.sample.path()
print(pysgras.sample.notice(SAMPLE))

sp = pysgras.read_points(SAMPLE / "points")
l1 = pysgras.read_points(SAMPLE / "points", signal="L1", pol="LHCP")      # filters applied while reading
```

`read_points` reads a folder written by `pysgras extract`. The filters `start`, `end`, `sat_id`, `signal`,
`pol` and `mission` are applied while reading: only the matching files and row groups are read, so a large
folder does not have to fit into memory. `columns` reads a subset of the columns. `read_table` reads any
other table written by the package (Level 2 products, reference data) and merges the columns of files of
different product versions.

The receivers track GPS (L1, L5) and Galileo (E1, E5a) and record the left-hand (LHCP) and right-hand (RHCP)
circular polarizations. `gnss_system` names the constellation, `signal` the band (`L1` for L1 and E1, `L5`
for L5 and E5a) and `pol` the polarization. The main columns are

| Column | Unit | Content |
|----------------------------------------------------|------------|------------------------------------------------------------|
| `time` | UTC | time of the measurement |
| `mission`, `sat_id`, `granule_id`, `product_version` | | source of the row (`sat_id` is `HG1` or `HG2`) |
| `track_id`, `channel` | | track number in the granule, receiver channel |
| `gnss_system`, `prn`, `signal`, `pol` | | transmitter and signal |
| `sp_lat`, `sp_lon` | degree | position of the specular point, longitude from -180 to 180 |
| `inc_angle` | degree | incidence angle at the specular point |
| `reflectivity`, `nbrcs`, `snr` | dB | surface reflectivity, normalized bistatic radar cross section, signal-to-noise ratio |
| `coherence` | | coherence of the reflection |
| `qflags` | | quality flags as one bit mask |

The HydroGNSS reader adds further columns behind them, for example the antenna gain towards the specular point
(`antenna_gain_db`), the land cover class (`land_type`, ESA CCI codes, 210 is water), the distance to the coast
(`coast_km`, negative over land) and the noise terms. The complete list with types and source variables is in
[Canonical schema](schema.md). In Python, `pysgras.COLUMNS` holds the main columns with unit and description.

## Ground tracks

`pysgras.plot.tracks` draws the points of a table on a map, coloured by any column. A column of classes
(satellite, signal, land cover) gives one colour per class, a column of values (reflectivity, SNR) a colour
scale.

```python
from pysgras.plot import map_panels, tracks

BBOX = (112.0, -44.0, 154.0, -10.0)                # lon_min, lat_min, lon_max, lat_max
fig, axes = map_panels(BBOX, sea="#e6eff7", states=False)
tracks(l1, BBOX, color_by="reflectivity", ax=axes[0], cmap="jet", vmin=-34, vmax=-14,
       label="Reflectivity (dB)")
pysgras.sample.mark(fig)                           # says so on the figure when the sample is synthetic
fig.savefig("tracks.png", dpi=300)
```

Two satellites give about 12 000 GPS L1 LHCP points over the box of the sample in one day, along narrow lines
and not as an image. `map_panels` draws the coast lines with cartopy; `basemap=False` draws plain longitude and
latitude axes, for example on a computer without internet access. `map_axes` places one map into a figure that
also holds other plots, as in the notebook, where a map is shown next to a profile along one track.

## One track across a coast

Selecting the rows of one granule and track and sorting them by time gives a profile along the track. The
notebook follows track 149 of granule `HG1_L1_20261017_H00` from the interior of Australia to the Southern
Ocean. `pysgras.analysis.haversine_km` gives the distance between consecutive points, and the land cover class
separates land and water.

```python
tr = l1[(l1["granule_id"] == "HG1_L1_20261017_H00") & (l1["track_id"] == 149)].sort_values("time")
sea = tr["land_type"] == 210
```

Over land the reflectivity changes by many decibels within a few kilometres: smooth ground, salt lakes and
inland water reflect strongly, rough and vegetated ground weakly. Over the sea it stays in a narrow band. No
quality screening is applied in this notebook, because the usual screening by signal-to-noise ratio would
remove most of the weak sea reflections ([Quality screening and gridding](quality-gridding.md)).

## From the raw file to the table

The sample holds a reduced copy of one Level 1 granule in `raw/HG1_L1_20261017_H00/`: the metadata file
`metadata_L1_merged.nc` with the tracks that cross the box, and the map file `DDMs.nc` with the maps of track
149. The full files of this granule have about 430 and 380 MB.

```bash
pysgras inspect data/sample/raw/HG1_L1_20261017_H00/metadata_L1_merged.nc --tracks 1
pysgras read data/sample/raw/HG1_L1_20261017_H00/metadata_L1_merged.nc --aoi=112,-44,154,-10 --out g.parquet
```

`pysgras inspect` prints the structure of a file: root attributes (processor versions, flag thresholds),
datasets with shape and type, and the groups of the first tracks (`--tracks`). `pysgras read` turns one
granule into the point table; `--head N` prints the first rows and `--out` writes a Parquet file. In Python:

```python
from pysgras.missions.hydrognss import read_l1, read_ddms

meta = SAMPLE / "raw" / "HG1_L1_20261017_H00" / "metadata_L1_merged.nc"
g = read_l1(str(meta), bbox=BBOX, granule_id="HG1_L1_20261017_H00", sat_id="HG1")
maps = read_ddms(str(meta.with_name("DDMs.nc")), 149, 0, metadata=str(meta))   # track 149, channel 0
```

`read_l1` gives the same rows as the stored table of this granule. It reads a file on disk or, through the
same code, a file on the server ([Server access and extraction](access.md)). `read_ddms` reads the
delay-Doppler maps of one track and channel; channel 0 is GPS L1 LHCP. The notebook stacks the delay waveforms
of the track along its path and shows the maps at a land point and a sea point
([Delay-Doppler maps](ddm.md)).

## Next steps

| Chapter | Notebook | Content |
|---------------------------------------------------------|------------|------------------------------------|
| [Server access and extraction](access.md) | 02 | where the tables come from |
| [Delay-Doppler maps](ddm.md) | 03 | the maps behind the reflectivity |
| [Quality screening and gridding](quality-gridding.md) | 04 | flags, presets and the EASE-Grid 2.0 |
| [Soil-moisture maps and reference data](soil-moisture.md) | 05 | Level 2 soil moisture and SMAP |
