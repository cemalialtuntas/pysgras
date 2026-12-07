# Troubleshooting

## Server access

| Message or behaviour | Cause and remedy |
|----------------------------------------|----------------------------------------------------------------------|
| `SFTP user not set` | No account in the settings. Fill in `pysgras.toml` or set `PYSGRAS_SFTP_USER` and `PYSGRAS_SFTP_PASSWORD` ([Configuration](configuration.md)). `pysgras config` shows which file was used. |
| `connect failed ... server unreachable (network, firewall, outage or blocked IP)` | Outgoing connections to port 2222 are blocked or the server is down. Some institutional networks block this port; a home network usually works. PySGRAS tries six times with growing pauses before it gives up. |
| `connect failed ... login rejected (session limit or wrong credentials)` | Wrong user name or password, or too many open sessions of the same account. The server rejected logins above about four parallel sessions; keep `workers` at 4 or lower and close other sessions of the account. |
| An extraction is slow | The transfer rate of the server changes from day to day (0.27 to 3.75 MB/s were measured). Use the track index, start long runs at night, and let them resume. |
| A run stopped | Start the same command again. The manifest of the output folder records every finished granule, so the run continues where it stopped and retries the failed granules. |
| A granule ends as `failed` | The message column of the manifest (`_manifest.sqlite`) holds the error. A second run retries it. |

## Command line

| Message or behaviour | Cause and remedy |
|----------------------------------------|----------------------------------------------------------------------|
| `error: argument --aoi: expected one argument` with a box like `-103,33.5,-94.5,40` | A value that starts with a minus sign is read as an option. Write `--aoi=-103,33.5,-94.5,40`. |
| `give --start and --end ...`, exit code 2 | A required argument is missing; `pysgras <command> --help` lists the arguments ([Command line](cli.md)). |
| The command is not found | The environment where PySGRAS is installed is not active. Activate it (`.venv\Scripts\Activate.ps1` on Windows, `source .venv/bin/activate` elsewhere) or run `python -m pysgras`. |

## Sample data

| Message or behaviour | Cause and remedy |
|----------------------------------------|----------------------------------------------------------------------|
| `PySGRAS sample data not found` | Install it with `pysgras sample`, or set `PYSGRAS_SAMPLE` to its folder. The notebooks look for `data/sample` in the working folder and the folders above it. |
| `the sample archive has no public address yet` | A development version made before the first release does not know the address of the archive. Give a local copy: `pysgras sample --from FILE.zip`. |
| `sample data not installed`, exit code 3 | The archive holds HydroGNSS data and the ESA terms were not accepted. Add `--accept-esa-terms` after reading the terms. |
| Figures say "synthetic sample data" | The synthetic archive is installed. Its values are invented ([Sample data](sample-data.md)). |

## Maps and plots

| Message or behaviour | Cause and remedy |
|----------------------------------------|----------------------------------------------------------------------|
| A notebook stops at the first map without internet access | cartopy downloads the coast lines at first use. Set `PYSGRAS_BASEMAP=0` before starting the notebook, or run it once with internet access. |
| Maps have plain axes and no coast lines | cartopy is not installed (`pip install "pysgras[plot]"`) or `basemap=False` was given. |
| A map has many empty cells | A 25 km cell is seen a few times per month by two satellites. Use a longer period or the 36 km grid, or fill small gaps for the display with `fill_gaps` ([Time series and comparisons](analysis.md)). |

## Product versions

| Message or behaviour | Cause and remedy |
|----------------------------------------|----------------------------------------------------------------------|
| `unknown processor version ...: using ...` | The file comes from a processor version without its own variable map. PySGRAS uses the default map and reports the variables it did not find in `varmap_missing` of the reader statistics. Check these columns before using them, and please report the version as an issue. |
| Columns are missing after reading a table with pandas | `pandas.read_parquet` takes the columns of the first file only. Files of different product versions can have different columns; `pysgras.read_table` merges them. |
| `column ... not in table (extracted with an older varmap?); criterion ... skipped` | A quality criterion needs a column that the files of this version do not have ([Level 2 and Level 3 products](l2-l3.md)). |

## Time

All times are UTC. A granule is named by its centre hour, so granule `H00` of a day starts at 21 UTC of the day
before. A query for the granules of one day can therefore return points of the evening before.

## Scripts on Windows

The extraction runs its workers in separate processes. On Windows a script that calls `run_extract` or
`run_index` with more than one worker must start its work under `if __name__ == "__main__":`, otherwise every
worker process runs the script again.

```python
from pysgras.filters import AOI
from pysgras.pipeline import run_extract

if __name__ == "__main__":
    run_extract("2026-10-01", "2026-10-31", AOI.from_bbox((112, -44, 154, -10)), "data/points")
```

## Building this manual

`tools/build_manual.py` stops with `pandoc not found` or `xelatex not found` when Pandoc or a TeX distribution
is missing. On Windows both are installed for the current user with
`winget install --id JohnMacFarlane.Pandoc` and `winget install --id MiKTeX.MiKTeX`. MiKTeX installs missing LaTeX
packages on first use when this is switched on: `initexmf --set-config-value=[MPM]AutoInstall=1`.

## Reporting a problem

Please open an issue in the repository with the command or code, the full message, the output of
`pysgras --version` and, for server problems, the date and granule. Do not include your password or
`pysgras.toml`.
