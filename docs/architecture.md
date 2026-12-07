# Architecture

This page lists the design rules of the package and the steps of the two extraction pipelines. The
[Workflow overview](workflow.md) shows how the parts work together.

## Principles

1. Mission-agnostic core, mission adapters under `pysgras.missions`.
2. One canonical specular-point table (see [schema](schema.md)).
3. Native variable names live in versioned YAML varmaps, not in code.
4. Read only what is needed: large L1 files in place over SFTP, small L2/L3 files from a local mirror.
   Resumable via an SQLite manifest.
5. Package code stays general; scripts of single studies stay outside the package.
6. No mission data in the repository; tests use synthetic NetCDF files.

## Pipelines

L1 (`pysgras extract`), default mode `remote`:

```
granule list -> track index (skip granules and tracks outside the AOI)
             -> [process pool, one SFTP session each] read the tracks in place through a block cache
             -> polygon clip -> Parquet (one file per granule) -> manifest
```

A mirrored granule is read from disk instead. Mode `download` fetches the whole file first
(downloads in a thread pool, reading in the main thread); mode `local` uses only the mirror.

L2 and L3 (`pysgras extract --product`):

```
file list -> L1 track index (skip L2 granules outside the AOI) -> download into the mirror if missing
          -> read locally -> AOI and polygon clip -> Parquet (L2, L3 SSM) or NetCDF (L3 FT, FB) -> manifest
```

Every run is resumable through an SQLite manifest per output table.

## Storage

`<root>/mission=<m>/sat_id=<s>/year=<YYYY>/month=<MM>/<granule_id>.parquet` (zstd).
Readers push partition and time filters down to Parquet.

## Grids

EASE-Grid 2.0 global (EPSG:6933): 36, 25, 9, 3, 1 km. 25 km matches HydroGNSS L2/L3.
