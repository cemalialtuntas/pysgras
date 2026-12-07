# Local mirror and offline use

Files downloaded once are reused instead of the server. The mirror layout is
`<mirror_dir>/<granule_id>/<file name>`, the same as `pysgras get --out data/raw`, so earlier
downloads already belong to it. Default `mirror_dir = "data/raw"` (`[run]` in `pysgras.toml` or
`PYSGRAS_MIRROR_DIR`; an empty string disables the mirror).

```bash
pysgras mirror --start 2026-08-01 --end 2026-08-07 --sat 1          # metadata files (kinds: l1)
pysgras mirror --start 2026-08-01 --end 2026-08-01 --kinds calibration ddm
pysgras mirror --status
```

`--kinds` takes file kinds (`l1_metadata`, `ddm`, `coherent`, `direct_l1`, `bb_zenith_l5`, ...) or
the groups `l1` and `calibration` (two direct-signal and six blackbody files). A local file of the
server size is kept; an interrupted download resumes from its `.part` file.

## Reading from the mirror

| command | mirrored granule | other granules |
| --- | --- | --- |
| `extract` (`--mode remote`, default) | read locally, no connection | read in place over SFTP |
| `extract --mode local` | read locally | left out and not marked, so a later remote run does them |
| `read --date ...` | read locally | read in place |

`--no-mirror` makes `extract` and `read` ignore the mirror. Local reads use a complete track index
of the same file (same size) to skip tracks; they do not change the index. `extract --mode local`
never opens a connection, so it works without network and without credentials.

## Coherent-channel tables

`extract --table coherent` stores the 25 Hz coherent-channel samples (see the schema page) in the
same partition layout, one Parquet file per granule, without forcing them to the 1 Hz schema.
`--channels 0 1` keeps only the L1/E1 front ends.

```bash
pysgras extract --table coherent --start 2026-08-01 --end 2026-08-07 --aoi 70,15,80,25 --out data/cc
```
