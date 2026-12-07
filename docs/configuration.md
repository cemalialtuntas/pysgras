# Configuration

PySGRAS needs settings only for the HydroGNSS server and for the reference data sources. The examples on the
sample data run without any settings.

## Settings file

The settings are kept in a TOML file. `pysgras.example.toml` of the repository is the template: copy it to
`pysgras.toml` in your working folder and fill in your account. The file holds passwords, so it must stay out
of version control (the `.gitignore` of the repository already excludes it) and should be readable only by you.

```toml
[sftp]
host = "sftp.hydrognss.org"
port = 2222
user = "your user name"
password = "your password"
```

PySGRAS uses the first file it finds in this order:

1. the file given with `--config FILE` (command line) or `load_settings(path)` (Python),
2. the file in the environment variable `PYSGRAS_CONFIG`,
3. `pysgras.toml` in the working folder or in one of the folders above it,
4. `~/.config/pysgras/config.toml` in your home folder.

Environment variables override the values of the file. The defaults apply to everything that is set in
neither place.

## Keys

| Section and key | Environment variable | Default | Meaning |
|--------------------|------------------------|----------------|----------------------------------------|
| `[sftp] host` | `PYSGRAS_SFTP_HOST` | `sftp.hydrognss.org` | HydroGNSS data server |
| `[sftp] port` | `PYSGRAS_SFTP_PORT` | 2222 | SFTP port |
| `[sftp] user` | `PYSGRAS_SFTP_USER` | empty | user name of the HydroGNSS account |
| `[sftp] password` | `PYSGRAS_SFTP_PASSWORD` | empty | password of the account |
| `[sftp] key_file` | `PYSGRAS_SFTP_KEY` | empty | private key file, instead of the password |
| `[sftp] root` | `PYSGRAS_SFTP_ROOT` | empty | folder above `HydroGNSS-1/` and `HydroGNSS-2/`; empty when they are in the login folder |
| `[sftp] timeout` | | 60 | connection timeout in seconds |
| `[sftp] request_kb` | `PYSGRAS_SFTP_REQUEST_KB` | 64 | size of one read request in KiB |
| `[run] workers` | `PYSGRAS_WORKERS` | 4 | parallel server sessions |
| `[run] work_dir` | | `scratch` | folder of temporary raw files, deleted after processing |
| `[run] index_dir` | `PYSGRAS_INDEX_DIR` | `data/index` | folder of the track index; empty switches the index off |
| `[run] mirror_dir` | `PYSGRAS_MIRROR_DIR` | `data/raw` | folder of local copies of product files; empty switches the mirror off |
| `[earthdata] user`, `password` | `PYSGRAS_EARTHDATA_USER`, `PYSGRAS_EARTHDATA_PASSWORD` | empty | NASA Earthdata Login, for SMAP |
| `[cds] key` | `PYSGRAS_CDS_KEY` | empty | API key of the Copernicus Climate Data Store, for ERA5-Land |
| `[cds] url` | `PYSGRAS_CDS_URL` | `https://cds.climate.copernicus.eu/api` | address of the Climate Data Store |

Relative folders are taken from the working folder. Two further environment variables are read by the
package: `PYSGRAS_SAMPLE` (folder of the sample data, see [Sample data](sample-data.md)) and, in the example
notebooks, `PYSGRAS_BASEMAP=0` (maps without the cartopy coast lines, for computers without internet access).

## Check the settings

```bash
pysgras config                 # the settings in use, with passwords and keys shown as ***
pysgras ls HydroGNSS-1/L1A_L1B # a first request to the server
```

The row `source` of `pysgras config` names the file the settings came from, with `+env` added when
environment variables changed them. In Python, `pysgras.config.load_settings()` returns the same values as a `Settings` object.

## Accounts

| Source | Account | Where to register |
|--------------------|----------------------------------------|------------------------------|
| HydroGNSS Level 1, 2 and 3 | HydroGNSS user account (SFTP) | <https://www.hydrognss.org> |
| SMAP Level 3 soil moisture | NASA Earthdata Login | <https://urs.earthdata.nasa.gov> |
| ERA5-Land rainfall | Copernicus Climate Data Store; the ERA5-Land licence is accepted once on the web site | <https://cds.climate.copernicus.eu> |
| USCRN station data | none | |

## Network

The HydroGNSS server is reached over SFTP on port 2222. Some institutional networks block outgoing
connections to this port; the commands then stop with a connection timeout. A home network or a network
without this block works.

Every request to the server waits for the answer, about 70 ms per request from Istanbul. PySGRAS therefore
reads in blocks with several requests on the way at the same time, and keeps a track index so that requests for
tracks outside the area are not made at all ([Track index and passes](track-index.md)). The transfer rate of
the server changes from day to day. Rates between 0.27 and 3.75 MB/s were measured, so the same extraction can
take very different times. The server accepted up to about four parallel sessions, which is the default of
`workers`.
