"""User settings: SFTP credentials, accounts of the reference data sources and run options.

Priority (low to high): defaults < config file < environment variables.
Config file search order: explicit path, $PYSGRAS_CONFIG, ./pysgras.toml (and parents),
~/.config/pysgras/config.toml. Credentials never belong in the repository.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

__all__ = ["load_settings", "Settings"]

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

DEFAULT_HOST = "sftp.hydrognss.org"
DEFAULT_PORT = 2222


@dataclass(frozen=True)
class Settings:
    """Settings of a session: server access, folders and accounts of the reference data.

    Made by ``load_settings`` from the defaults, a ``pysgras.toml`` file and environment variables.
    ``workers`` is the number of parallel server sessions, ``index_dir`` the folder of the track index,
    ``mirror_dir`` the folder of the local copies, ``source`` tells where the values came from.
    Passwords and keys are never shown by ``repr``.
    """

    sftp_host: str = DEFAULT_HOST
    sftp_port: int = DEFAULT_PORT
    sftp_user: str = ""
    sftp_password: str = field(default="", repr=False)
    sftp_key_file: str = ""
    sftp_root: str = ""
    sftp_timeout: float = 60.0
    sftp_request_kb: int = 64  # SFTP read request size; 64 KiB about 15 % faster than 32 (2026-11-25)
    workers: int = 4  # the HydroGNSS server rejected logins beyond about 4 parallel sessions
    work_dir: str = "scratch"
    index_dir: str = "data/index"  # per-granule track index (empty string disables it)
    mirror_dir: str = "data/raw"   # local copies <mirror_dir>/<granule_id>/<file> (empty disables)
    earthdata_user: str = ""       # NASA Earthdata Login (pysgras.reference.smap)
    earthdata_password: str = field(default="", repr=False)
    cds_url: str = "https://cds.climate.copernicus.eu/api"  # Copernicus Climate Data Store (era5land)
    cds_key: str = field(default="", repr=False)
    source: str = "defaults"

    def masked(self) -> dict:
        """The settings as a dict with passwords and keys replaced by ``***``."""
        d = {f.name: getattr(self, f.name) for f in fields(self)}
        for secret in ("sftp_password", "earthdata_password", "cds_key"):
            d[secret] = "***" if getattr(self, secret) else ""
        return d


_ENV = {
    "PYSGRAS_SFTP_HOST": ("sftp_host", str),
    "PYSGRAS_SFTP_PORT": ("sftp_port", int),
    "PYSGRAS_SFTP_USER": ("sftp_user", str),
    "PYSGRAS_SFTP_PASSWORD": ("sftp_password", str),
    "PYSGRAS_SFTP_KEY": ("sftp_key_file", str),
    "PYSGRAS_SFTP_ROOT": ("sftp_root", str),
    "PYSGRAS_WORKERS": ("workers", int),
    "PYSGRAS_SFTP_REQUEST_KB": ("sftp_request_kb", int),
    "PYSGRAS_INDEX_DIR": ("index_dir", str),
    "PYSGRAS_MIRROR_DIR": ("mirror_dir", str),
    "PYSGRAS_EARTHDATA_USER": ("earthdata_user", str),
    "PYSGRAS_EARTHDATA_PASSWORD": ("earthdata_password", str),
    "PYSGRAS_CDS_URL": ("cds_url", str),
    "PYSGRAS_CDS_KEY": ("cds_key", str),
}


def _candidate_files(path: str | os.PathLike | None) -> list[Path]:
    out = []
    if path:
        out.append(Path(path))
    if os.environ.get("PYSGRAS_CONFIG"):
        out.append(Path(os.environ["PYSGRAS_CONFIG"]))
    here = Path.cwd()
    out.extend(d / "pysgras.toml" for d in (here, *here.parents))
    out.append(Path.home() / ".config" / "pysgras" / "config.toml")
    return out


def load_settings(path: str | os.PathLike | None = None) -> Settings:
    """Read the settings: defaults, then the config file, then environment variables.

    The config file is ``path`` if given, else ``$PYSGRAS_CONFIG``, else ``pysgras.toml`` in the working
    folder or one of its parents, else ``~/.config/pysgras/config.toml``. Environment variables
    (``PYSGRAS_SFTP_USER``, ``PYSGRAS_SFTP_PASSWORD``, ...) override the file.
    """
    s = Settings()
    for p in _candidate_files(path):
        if p.is_file():
            with open(p, "rb") as f:
                cfg = tomllib.load(f)
            sftp = cfg.get("sftp", {})
            run = cfg.get("run", {})
            edl = cfg.get("earthdata", {})
            cds = cfg.get("cds", {})
            s = replace(
                s,
                sftp_host=sftp.get("host", s.sftp_host),
                sftp_port=int(sftp.get("port", s.sftp_port)),
                sftp_user=sftp.get("user", s.sftp_user),
                sftp_password=sftp.get("password", s.sftp_password),
                sftp_key_file=sftp.get("key_file", s.sftp_key_file),
                sftp_root=sftp.get("root", s.sftp_root),
                sftp_timeout=float(sftp.get("timeout", s.sftp_timeout)),
                sftp_request_kb=int(sftp.get("request_kb", s.sftp_request_kb)),
                workers=int(run.get("workers", s.workers)),
                work_dir=run.get("work_dir", s.work_dir),
                index_dir=run.get("index_dir", s.index_dir),
                mirror_dir=run.get("mirror_dir", s.mirror_dir),
                earthdata_user=edl.get("user", s.earthdata_user),
                earthdata_password=edl.get("password", s.earthdata_password),
                cds_url=cds.get("url", s.cds_url) or s.cds_url,
                cds_key=cds.get("key", s.cds_key),
                source=str(p),
            )
            break
    updates = {}
    for env, (name, typ) in _ENV.items():
        if os.environ.get(env):
            updates[name] = typ(os.environ[env])
    if updates:
        s = replace(s, **updates, source=s.source + "+env")
    return s
