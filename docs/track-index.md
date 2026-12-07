# Track index and passes

Every request to the HydroGNSS server waits for its answer (about 70 ms from Istanbul, more for large
requests), and finding which of the 120 to 270 tracks of a granule cross an area of interest (AOI)
needs several requests per track.
The track index stores, per granule and track, the epoch counts, latitude and longitude ranges, time
span, transmitter ids and a decimated track path (every 10 s). With it:

- repeat reads skip tracks outside the AOI without touching the file (about 10 times faster),
- `pysgras passes` lists the tracks that cross an AOI in a period without server access.

The index lives in `data/index/<sat>/<yyyy-mm>/<granule>.parquet` (about 100 KB per granule; set
`index_dir` under `[run]` in `pysgras.toml` to move it, `""` disables it). It is filled as a by-product
of `pysgras extract` and `pysgras read`, and built completely with `pysgras index`. A granule whose
file size changes on the server (reprocessing) is indexed again.

## Commands

```bash
# build once for the whole archive (about 160 s per granule with 4 workers; resumable)
pysgras index --start 2026-06-01 --end 2026-11-27

# bring it up to date: per satellite from 7 days before its newest indexed granule to today
pysgras index --update

# what is in the index (no server access)
pysgras index --status

# tracks crossing an AOI in a period (no server access); --out writes a CSV
pysgras passes --aoi=-12,28,0,36 --start 2026-08-01 --end 2026-08-31
```

`--recheck-days` (default 7) sets how many days before the newest indexed granule are checked again,
so granules published late and reprocessed files are picked up. Complete indexes inside that window
cost only a directory listing.

## Nightly update

### Windows (Task Scheduler)

```powershell
# in the repository folder
.\tools\windows\register_nightly_update.ps1              # daily at 03:17
.\tools\windows\register_nightly_update.ps1 -Time 23:40  # other time
Start-ScheduledTask -TaskName "PySGRAS index update"     # run once now
.\tools\windows\unregister_nightly_update.ps1            # remove
```

The task runs `pysgras index --update` and `pysgras index --status` for the current user, writes
`logs\index_update_<date>.log` (last 30 kept), needs the network, and starts as soon as possible if
the computer was off or asleep at the set time.

### Linux or macOS (cron)

```bash
crontab -e
# add (adjust the path):
17 3 * * * cd /path/to/pysgras && .venv/bin/pysgras index --update >> logs/index_update.log 2>&1
```
