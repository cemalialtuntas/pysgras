# Benchmarks

`pysgras benchmark` times the main access paths and writes one CSV row per run, plus an
environment file (`<out>.json`) with the package versions, CPU, SFTP block and request sizes and
the median SFTP round-trip time. The paper tables are made from these files.

```bash
pysgras benchmark                                   # all cases, default AOIs and granules
pysgras benchmark --cases local query               # no network
pysgras benchmark --repeat-remote 3 --out benchmarks/results/home.csv
```

## Cases

| case | what is timed |
| --- | --- |
| `local_index` | complete track index of a local `metadata_L1_merged.nc` |
| `local_read` | AOI read of a local file, `noindex` and `index` |
| `query` | `trackindex.query` over the whole index directory (no data file is opened) |
| `remote_read` | AOI read in place over SFTP, `noindex` and `index` |
| `download` | download of the whole metadata file |
| `remote_ddm` | in-place read of the first k DDMs (`k1`, `k5`) of one track, channel 0, with the metadata terms |

## Settings

- AOIs: squares of 2, 10, 20 and 40 degrees around (75 E, 20 N), plus the global box
  (`--center`, `--sizes`). The centre has dense HG1 coverage in the 03-09 UTC granules.
- Local files: `data/raw/*/metadata_L1_merged.nc` (`--local`).
- Remote granules: those of the local files, so local and remote runs read the same files
  (`--remote`). The defaults are HG1 2026-06-15 H06 (L1Merge 1.4.3.2) and HG1 2026-08-01 H06
  (1.4.4.1).
- The `index` mode uses a temporary copy of the granule index from `--index-dir`; the user index
  is never changed. The DDM track is the longest indexed track that crosses the 10 degree box of
  the last remote granule.
- Every timed remote run opens a fresh SFTP session. The connection time is written to `message`
  (`connect_s`) and is not part of `seconds`.
- Repeats: `--repeat` (local and query, default 3) and `--repeat-remote` (default 1). The order of
  the two read modes alternates between repeats.

## CSV columns

`case, mode, granule_id, version, file_mb, aoi, aoi_deg, repeat, seconds, n_points, n_items,
tracks_total, tracks_candidate, tracks_used, tracks_skipped_index, requests, mb_read, status,
message`. `n_items` is the number of index tracks (`local_index`, `query`) or DDMs
(`remote_ddm`). Rows are appended while the run goes on, so an interrupted run keeps its rows.

Results contain timings and granule ids only, no mission data.
