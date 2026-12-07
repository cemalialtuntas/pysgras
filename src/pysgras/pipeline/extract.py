"""Stage A: one granule of L1 metadata -> filtered Parquet (1 Hz points or 25 Hz coherent table).

Access modes:
  remote   : read the remote HDF5 file in place through BlockCacheFile (no download);
             a copy in the local mirror is read instead when there is one.
  download : download the whole metadata file, read locally, delete.
  local    : read only mirrored files (no server).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from pysgras.access import trackindex
from pysgras.access.catalog import Granule, find_file
from pysgras.access.remotefile import BlockCacheFile
from pysgras.access.sftp import SFTPClient
from pysgras.filters.spatial import AOI, clip
from pysgras.io import write_points
from pysgras.missions.hydrognss.l1 import build_track_index, read_l1_metadata

__all__ = ["download_granule", "ExtractResult", "read_local_granule", "read_remote_coherent",
           "read_remote_ddms", "read_remote_granule", "remote_metadata_path"]

log = logging.getLogger(__name__)

# Block size balances request count against over-reading. Benchmark HG1 2026-08-01 H06
# (Istanbul, about 70 ms / 3.5 MB/s): 128 KiB 21.4 s / 11 MB, 256 KiB 24.4 s / 16.7 MB,
# 512 KiB 35.4 s / 26.9 MB. Tune with `pysgras read --block-kb`.
BLOCK_SIZE = 128 << 10
MAX_BLOCKS = 512


@dataclass
class ExtractResult:
    """Outcome of the extraction of one granule.

    ``status`` is ``done``, ``empty`` (no point in the area), ``missing`` (no file on the server) or
    ``failed``; ``nbytes`` and ``seconds`` give the cost, ``stats`` the counters of the reader.
    """

    granule_id: str
    status: str  # done | empty | missing | failed
    n_points: int = 0
    nbytes: int = 0
    seconds: float = 0.0
    message: str = ""
    stats: dict = field(default_factory=dict)


def remote_metadata_path(client: SFTPClient, granule: Granule, kind: str = "l1_metadata"
                         ) -> tuple[str | None, int]:
    """Server path and size in bytes of the file of ``kind`` in the folder of a granule; ``(None, 0)`` if it
    is not there."""
    try:
        entries = client.listdir_attr(granule.remote_dir)
    except FileNotFoundError:
        return None, 0
    names = [e[0] for e in entries if not e[2]]
    fname = find_file(names, kind)
    if fname is None:
        return None, 0
    size = next(e[1] for e in entries if e[0] == fname)
    return f"{granule.remote_dir}/{fname}", size


def _load_index(index_dir, granule: Granule, size: int) -> tuple[dict, dict]:
    if not index_dir:
        return None, {}
    got = trackindex.load(trackindex.index_path(index_dir, granule), file_size=size)
    return got if got is not None else ({}, {})


def _save_index(index_dir, granule: Granule, size: int, entries, meta: dict, version=None) -> None:
    if not index_dir or entries is None:
        return
    meta = {**meta, "granule_id": granule.id, "file_size": int(size)}
    if version:
        meta.setdefault("L1Merge_ProcessorVersion", version)
    try:
        trackindex.save(trackindex.index_path(index_dir, granule), entries, meta)
    except OSError as e:  # pragma: no cover - index is an optimisation only
        log.warning("could not write track index for %s: %s", granule.id, e)


def read_remote_granule(client: SFTPClient, granule: Granule, aoi: AOI, varmap=None,
                        block_size: int = BLOCK_SIZE, max_blocks: int = MAX_BLOCKS,
                        prefilter: bool = True, stats: dict | None = None,
                        index_dir: str | Path | None = None) -> pd.DataFrame | None:
    """Read one granule in place over SFTP. Returns None if the file is absent.

    ``index_dir``: per-granule track index (see ``pysgras.access.trackindex``); used to skip
    tracks outside the AOI and updated with what this read learns. None or "" disables it.
    """
    path, size = remote_metadata_path(client, granule)
    if path is None:
        return None
    entries, meta = _load_index(index_dir, granule, size)
    n_known = len(entries) if entries is not None else 0
    cf = BlockCacheFile(client.open(path), block_size, max_blocks, size=size)
    st: dict = {}
    try:
        df = read_l1_metadata(cf, varmap=varmap, bbox=aoi.bbox, granule_id=granule.id,
                              sat_id=granule.sat_id, prefilter=prefilter, stats=st, index=entries)
    finally:
        cf.close()
    _save_index(index_dir, granule, size, entries, meta,
                (st.get("granule_attrs") or {}).get("L1Merge_ProcessorVersion"))
    st.update(cf.counters(), file_mb=round(size / 1e6, 1), index_tracks_before=n_known)
    if stats is not None:
        stats.update(st)
    if aoi.geometry is not None and len(df):
        df = clip(df, aoi)
    return df


def read_remote_coherent(client: SFTPClient, granule: Granule, aoi: AOI, varmap=None,
                         block_size: int = BLOCK_SIZE, max_blocks: int = MAX_BLOCKS,
                         channels=None, stats: dict | None = None,
                         index_dir: str | Path | None = None) -> pd.DataFrame | None:
    """25 Hz coherent-channel samples of one granule, read in place over SFTP (None if absent).

    The track index (if any) is used to skip tracks but not updated.
    """
    from pysgras.missions.hydrognss.coherent import read_coherent

    path, size = remote_metadata_path(client, granule)
    if path is None:
        return None
    entries, _ = _load_index(index_dir, granule, size)
    cf = BlockCacheFile(client.open(path), block_size, max_blocks, size=size)
    st: dict = {}
    try:
        df = read_coherent(cf, varmap=varmap, bbox=aoi.bbox, granule_id=granule.id,
                           sat_id=granule.sat_id, channels=channels, index=entries or None, stats=st)
    finally:
        cf.close()
    st.update(cf.counters(), file_mb=round(size / 1e6, 1))
    if stats is not None:
        stats.update(st)
    if aoi.geometry is not None and len(df):
        df = clip(df, aoi)
    return df

def download_granule(client: SFTPClient, granule: Granule, work_dir: Path,
                     kind: str = "l1_metadata", progress: bool = False) -> tuple[Path | None, int]:
    """Download one file of a granule. Returns (local path or None if absent, size)."""
    path, size = remote_metadata_path(client, granule, kind)
    if path is None:
        return None, 0
    local = Path(work_dir) / granule.id / path.rsplit("/", 1)[-1]
    client.download(path, local, progress=progress)
    return local, size


TABLES = ("points", "coherent")   # 1 Hz canonical points, 25 Hz coherent-channel samples


def store(df: pd.DataFrame, granule: Granule, out_root: Path, metadata: dict | None = None,
          table: str = "points") -> int:
    if len(df) == 0:
        return 0
    if metadata is None:
        metadata = df.attrs.get("granule_attrs")
    write_points(df, out_root, granule.id, granule.mission, granule.sat_id,
                 granule.day.year, granule.day.month, metadata=metadata, canonical=table == "points")
    return len(df)


def read_local_granule(path: Path, granule: Granule, aoi: AOI, varmap=None, table: str = "points",
                       channels=None, index_dir: str | Path | None = None,
                       stats: dict | None = None) -> pd.DataFrame:
    """Read one local (mirrored or downloaded) metadata file for an AOI.

    A complete track index of the same file (same size) is used to skip tracks; it is not changed.
    """
    entries = None
    if index_dir:
        got = trackindex.load(trackindex.index_path(index_dir, granule), file_size=Path(path).stat().st_size)
        entries = got[0] if got is not None and trackindex.is_complete(*got) else None
    st: dict = {}
    if table == "coherent":
        from pysgras.missions.hydrognss.coherent import read_coherent

        df = read_coherent(path, varmap=varmap, bbox=aoi.bbox, granule_id=granule.id,
                           sat_id=granule.sat_id, channels=channels, index=entries, stats=st)
    elif table == "points":
        df = read_l1_metadata(path, varmap=varmap, bbox=aoi.bbox, granule_id=granule.id,
                              sat_id=granule.sat_id, stats=st,
                              index=None if entries is None else dict(entries))
    else:
        raise ValueError(f"unknown table {table!r}; use one of {TABLES}")
    st["file_mb"] = round(Path(path).stat().st_size / 1e6, 1)
    if stats is not None:
        stats.update(st)
    if aoi.geometry is not None and len(df):
        df = clip(df, aoi)
    return df


def local_job(granule: Granule, path: str | Path, aoi: AOI, out_root: str, varmap=None,
              table: str = "points", channels=None, index_dir: str | None = None) -> ExtractResult:
    """Read and store one local file (no server). Top-level, so it also runs in a process pool."""
    t0 = time.perf_counter()
    st: dict = {}
    try:
        df = read_local_granule(Path(path), granule, aoi, varmap, table, channels, index_dir, st)
        n = store(df, granule, Path(out_root), metadata=st.get("granule_attrs"), table=table)
        return ExtractResult(granule.id, "done" if n else "empty", n, 0, time.perf_counter() - t0,
                             message="local", stats=st)
    except Exception as e:
        return ExtractResult(granule.id, "failed", seconds=time.perf_counter() - t0,
                             message=f"local {type(e).__name__}: {e}", stats=st)


def process_local(local: Path, granule: Granule, aoi: AOI, out_root: Path, varmap=None,
                  table: str = "points", channels=None) -> int:
    """Read, clip and store one downloaded granule file. Returns number of stored rows."""
    st: dict = {}
    df = read_local_granule(Path(local), granule, aoi, varmap, table, channels, None, st)
    return store(df, granule, Path(out_root), metadata=st.get("granule_attrs"), table=table)


def cleanup(local: Path) -> None:
    try:
        local.unlink(missing_ok=True)
        if local.parent.exists() and not any(local.parent.iterdir()):
            local.parent.rmdir()
    except OSError as e:  # pragma: no cover
        log.warning("could not delete %s: %s", local, e)


# --------------------------------------------------- process-pool worker --
_PROC_CLIENT: SFTPClient | None = None


def remote_job(granule: Granule, aoi: AOI, out_root: str, settings, varmap=None,
               block_size: int = BLOCK_SIZE, max_blocks: int = MAX_BLOCKS,
               index_dir: str | None = None, table: str = "points", channels=None,
               mirror_dir: str | None = None) -> ExtractResult:
    """Top-level worker (picklable) for ProcessPoolExecutor: one SFTP session per process.

    A file in ``mirror_dir`` is read locally instead (no connection is opened for it).
    """
    from pysgras.access.mirror import find_local

    local = find_local(mirror_dir, granule)
    if local is not None:
        return local_job(granule, local, aoi, out_root, varmap, table, channels, index_dir)
    global _PROC_CLIENT
    t0 = time.perf_counter()
    st: dict = {}
    try:
        if _PROC_CLIENT is None:
            _PROC_CLIENT = SFTPClient(settings).connect()
        if table == "coherent":
            df = read_remote_coherent(_PROC_CLIENT, granule, aoi, varmap, block_size, max_blocks,
                                      channels=channels, stats=st, index_dir=index_dir)
        else:
            df = read_remote_granule(_PROC_CLIENT, granule, aoi, varmap, block_size, max_blocks,
                                     stats=st, index_dir=index_dir)
        dt = time.perf_counter() - t0
        if df is None:
            return ExtractResult(granule.id, "missing", seconds=dt)
        n = store(df, granule, Path(out_root), metadata=st.get("granule_attrs"), table=table)
        return ExtractResult(granule.id, "done" if n else "empty", n,
                             int(st.get("mb_read", 0) * 1e6), dt, stats=st)
    except Exception as e:
        if _PROC_CLIENT is not None:
            _PROC_CLIENT.close()
            _PROC_CLIENT = None
        return ExtractResult(granule.id, "failed", seconds=time.perf_counter() - t0,
                             message=f"{type(e).__name__}: {e}", stats=st)


def index_job(granule: Granule, settings, index_dir: str, varmap=None,
              block_size: int = BLOCK_SIZE, max_blocks: int = MAX_BLOCKS,
              force: bool = False) -> ExtractResult:
    """Top-level worker: build the complete track index of one granule (no observables read)."""
    global _PROC_CLIENT
    t0 = time.perf_counter()
    try:
        if _PROC_CLIENT is None:
            _PROC_CLIENT = SFTPClient(settings).connect()
        path, size = remote_metadata_path(_PROC_CLIENT, granule)
        if path is None:
            return ExtractResult(granule.id, "missing", seconds=time.perf_counter() - t0)
        got = trackindex.load(trackindex.index_path(index_dir, granule), file_size=size)
        if got is not None and trackindex.is_complete(*got) and not force:
            return ExtractResult(granule.id, "done", len(got[0]), 0, time.perf_counter() - t0,
                                 message="already complete")
        cf = BlockCacheFile(_PROC_CLIENT.open(path), block_size, max_blocks, size=size)
        try:
            entries, meta = build_track_index(cf, varmap)
        finally:
            cf.close()
        _save_index(index_dir, granule, size, entries, meta)
        st = {**cf.counters(), "file_mb": round(size / 1e6, 1), "tracks_total": len(entries)}
        return ExtractResult(granule.id, "done", len(entries), int(st["mb_read"] * 1e6),
                             time.perf_counter() - t0, stats=st)
    except Exception as e:
        if _PROC_CLIENT is not None:
            _PROC_CLIENT.close()
            _PROC_CLIENT = None
        return ExtractResult(granule.id, "failed", seconds=time.perf_counter() - t0,
                             message=f"{type(e).__name__}: {e}")


def read_remote_ddms(client: SFTPClient, granule: Granule, track_id: int, channel: int, times=None,
                     *, block_size: int = BLOCK_SIZE, max_blocks: int = MAX_BLOCKS,
                     with_metadata: bool = True, max_n: int | None = None):
    """Read selected DDMs of one granule in place over SFTP. Returns (DDMSet, read counters).

    ``with_metadata``: also read DDMOutputNumericalScaling, tracking attributes and
    SpecularPathRangeOffset from the granule metadata file, so the DDMs are power counts.
    ``max_n``: with ``times=None``, read only the first ``max_n`` DDMs of the track.
    """
    from pysgras.missions.hydrognss.ddm import read_ddms

    path, size = remote_metadata_path(client, granule, kind="ddm")
    if path is None:
        raise FileNotFoundError(f"no DDM file in {granule.remote_dir}")
    mcf = None
    if with_metadata:
        mpath, msize = remote_metadata_path(client, granule)
        if mpath is not None:
            mcf = BlockCacheFile(client.open(mpath), block_size, max_blocks, size=msize)
    cf = BlockCacheFile(client.open(path), block_size, max_blocks, size=size)
    try:
        d = read_ddms(cf, track_id, channel, times, max_n=max_n, metadata=mcf)
    finally:
        cf.close()
        meta_counters = mcf.counters() if mcf is not None else {}
        if mcf is not None:
            mcf.close()
    d.path = path
    return d, {**cf.counters(), "file_mb": round(size / 1e6, 1),
               **{f"meta_{k}": v for k, v in meta_counters.items()}}
