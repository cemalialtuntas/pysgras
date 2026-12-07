"""Helpers shared by the reference-data modules."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

from pysgras import __version__

__all__ = []

USER_AGENT = f"pysgras/{__version__}"


def http_get(url: str, timeout: float = 60.0, retries: int = 3) -> bytes:
    """GET with a few retries (plain HTTPS, no account)."""
    last: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        time.sleep(2.0 * (attempt + 1))
    raise ConnectionError(f"cannot read {url}: {last}")


def days(start, end) -> pd.DatetimeIndex:
    """Days from ``start`` to ``end`` (inclusive), without time zone."""
    return pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize(), freq="D")


def write_table(df: pd.DataFrame, path: str | Path) -> Path:
    """Parquet written under a hidden temporary name first, so readers never see a partial file."""
    from pysgras.io import write_table as _write

    return _write(df, path)


def read_tables(path: str | Path, pattern: str, start=None, end=None) -> pd.DataFrame:
    """One table from a Parquet file, or from all files matching ``pattern`` in a folder."""
    path = Path(path)
    files = [path] if path.is_file() else sorted(path.glob(pattern))
    if not files:
        raise FileNotFoundError(f"no {pattern} in {path}")
    tables = [pd.read_parquet(f) for f in files]
    filled = [t for t in tables if len(t)]  # a day without data is an empty file
    df = pd.concat(filled, ignore_index=True) if filled else tables[0]
    if start is not None:
        df = df[df["date"] >= pd.Timestamp(start).normalize()]
    if end is not None:
        df = df[df["date"] <= pd.Timestamp(end).normalize()]
    return df.reset_index(drop=True)


def source_dir(path: str | Path, name: str) -> Path:
    """``path`` itself if it is a file or already the source folder, else ``path/<name>``."""
    path = Path(path)
    if path.is_file() or path.name == name or not (path / name).is_dir():
        return path
    return path / name
