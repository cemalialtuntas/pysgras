# Workflow overview

![Parts of PySGRAS and the flow of data through them](assets/manual/workflow.svg)

PySGRAS is used from the command line (`pysgras <command>`), from Python (`import pysgras`) or through the
example notebooks. The commands cover the steps that move data: listing, downloading, indexing, extracting and
fetching reference data. The analysis is done in Python on the tables that these steps write. The diagram shows
the parts of the package, the commands of each part (blue) and its Python modules (italics).

| Part | What it does | Chapter |
|----------------|------------------------------------------------------------|----------------------------------|
| Data sources | the HydroGNSS server, a local mirror of product files, the sample archives | [Server access and extraction](access.md), [Sample data](sample-data.md) |
| Access | lists granules, reads remote files in place, keeps the track index and the manifest of each run | [Server access and extraction](access.md), [Track index and passes](track-index.md), [Local mirror and offline use](mirror.md) |
| Readers | turn the product files into tables; the variable names of each processor version come from variable maps | [Quick start](quick-start.md), [Delay-Doppler maps](ddm.md), [Level 2 and Level 3 products](l2-l3.md) |
| Tables | Parquet tables of points and products, NetCDF grids of Level 3; the format version is stored in every table | [Outputs](outputs.md), [Canonical schema](schema.md) |
| Screening and gridding | areas, quality flags and presets, EASE-Grid 2.0 cells and statistics | [Quality screening and gridding](quality-gridding.md) |
| Reference data | SMAP Level 3 soil moisture, USCRN stations, ERA5-Land rainfall for a box and period | [Reference data](reference-data.md) |
| Analysis | Level 2 joined to Level 1, cell values, region time series, matching with reference data, coverage and revisit | [Time series and comparisons](analysis.md) |
| Figures | ground tracks, delay-Doppler maps, maps with a common colour bar | [Soil-moisture maps and reference data](soil-moisture.md) |

The settings (`pysgras.toml` or environment variables) hold the account and the folders of the index and the
mirror ([Configuration](configuration.md)).

## A typical session

1. Check the settings and the connection: `pysgras config`, `pysgras ls HydroGNSS-1`.
2. Build or update the track index: `pysgras index --update`.
3. See which tracks cross the area in the period: `pysgras passes --aoi=... --start ... --end ...`.
4. Extract the Level 1 points and, if needed, a Level 2 product: `pysgras extract ...`,
   `pysgras extract --product l2-ssm ...`.
5. Fetch reference data for the same box and period: `pysgras ref smap ...`.
6. In Python: read the tables, screen them, reduce them to cell values, make maps and time series, and compare
   with the reference data.

Steps 2 and 4 can run for hours over a long period. Both can be stopped and started again; they continue where
they stopped. Steps 3, 5 and 6 need no HydroGNSS server.

## From points to results

![Tables of the analysis and the functions between them](assets/manual/data-model.svg)

The Level 1 point table has one row per second, track, signal and polarization. A Level 2 product has one row
per second and track, with the keys of the Level 1 point it comes from, so `join_l2` adds its columns to the
Level 1 rows. For maps and time series the 1 Hz rows are reduced to cell values, one value per granule, track
and grid cell: `l1_cells` for the Level 1 reflectivity and `ssm_cells` for the Level 2 soil moisture.
`aggregate` gives the mean and the number of values of a period per cell, and `region_series` one value per
day for a region. `match_grid` and `match_stations` pair the cell values with the nearest reference value of
the same day, and `metrics` gives the bias, the RMSD, the unbiased RMSD, the correlation and the number of
pairs.
