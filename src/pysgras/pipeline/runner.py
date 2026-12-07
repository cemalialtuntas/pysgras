"""Parallel, resumable Stage A runner.

mode="remote" (default): granules are read in place over SFTP by a process pool
  (h5py/HDF5 is not thread-safe, so parallelism uses processes, one SFTP session each).
mode="download": whole files are downloaded by a thread pool and read serially in the
  main process; the number of downloaded-but-unprocessed files is bounded.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from concurrent.futures import (
    FIRST_COMPLETED,
    Future,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    as_completed,
    wait,
)
from pathlib import Path

from pysgras.access.catalog import Granule, granules_between
from pysgras.access.manifest import Manifest
from pysgras.access.sftp import SFTPClient
from pysgras.config import Settings, load_settings
from pysgras.filters.spatial import AOI
from pysgras.pipeline.extract import (
    BLOCK_SIZE,
    MAX_BLOCKS,
    cleanup,
    download_granule,
    index_job,
    process_local,
    remote_job,
)

__all__ = ["run_extract", "run_index", "update_ranges"]

log = logging.getLogger(__name__)


def run_extract(
    start: str,
    end: str,
    aoi: AOI,
    out_root: str | Path,
    sats: tuple[int, ...] = (1, 2),
    *,
    settings: Settings | None = None,
    workers: int | None = None,
    manifest_path: str | Path | None = None,
    varmap=None,
    retry_failed: bool = True,
    keep_raw: bool = False,
    mode: str = "remote",
    block_size: int = BLOCK_SIZE,
    max_blocks: int = MAX_BLOCKS,
    index_dir: str | Path | None = "settings",
    table: str = "points",
    channels: tuple[int, ...] | None = None,
    mirror_dir: str | Path | None = "settings",
) -> dict[str, int]:
    """Extract all granules of a period.

    ``index_dir``: track index directory ("settings" = from the config, default data/index; None
    or "" disables it). ``mirror_dir``: local copies read before the server ("settings" = from the
    config, default data/raw). ``mode="local"`` reads only mirrored granules and never connects;
    granules without a local file are left out (not marked), so a later remote run still does them.
    ``table``: "points" (1 Hz canonical) or "coherent" (25 Hz, ``channels`` optional).
    """
    settings = settings or load_settings()
    if index_dir == "settings":
        index_dir = settings.index_dir or None
    if mirror_dir == "settings":
        mirror_dir = settings.mirror_dir or None
    workers = workers or settings.workers
    out_root = Path(out_root)
    manifest = Manifest(manifest_path or out_root / "_manifest.sqlite")
    done = manifest.finished(retry_failed=retry_failed)
    todo = [g for g in granules_between(start, end, sats) if g.id not in done]
    log.info("%d granules to process (%d already finished), mode=%s, table=%s, workers=%d",
             len(todo), len(done), mode, table, workers)
    try:
        if mode == "remote":
            return _run_remote(todo, aoi, out_root, settings, workers, manifest, varmap,
                               block_size, max_blocks, index_dir, table, channels, mirror_dir)
        if mode == "download":
            return _run_download(todo, aoi, out_root, settings, workers, manifest, varmap, keep_raw,
                                 table, channels)
        if mode == "local":
            return _run_local(todo, aoi, out_root, manifest, varmap, index_dir, table, channels,
                              mirror_dir)
        raise ValueError(f"unknown mode {mode!r}")
    finally:
        manifest.close()


def _run_local(todo, aoi, out_root, manifest, varmap, index_dir, table, channels, mirror_dir):
    from pysgras.access.mirror import find_local
    from pysgras.pipeline.extract import local_job

    if not mirror_dir:
        raise ValueError("mode='local' needs a mirror directory (settings mirror_dir)")
    counts = {"done": 0, "empty": 0, "missing": 0, "failed": 0, "not_mirrored": 0}
    t_start = time.perf_counter()
    for g in todo:
        p = find_local(mirror_dir, g)
        if p is None:
            counts["not_mirrored"] += 1
            continue
        r = local_job(g, p, aoi, str(out_root), varmap, table, channels,
                      str(index_dir) if index_dir else None)
        manifest.mark(r.granule_id, r.status, r.n_points, r.nbytes, r.seconds, r.message)
        counts[r.status] += 1
        log.info("%s %s n=%d %.1f s %s", r.granule_id, r.status, r.n_points, r.seconds, r.message)
    log.info("finished (local): %s in %.0f s", counts, time.perf_counter() - t_start)
    return counts


MAX_CONSECUTIVE_CONNECT_FAILURES = 4


def _run_remote(todo, aoi, out_root, settings, workers, manifest, varmap, block_size, max_blocks,
                index_dir=None, table="points", channels=None, mirror_dir=None):
    counts = {"done": 0, "empty": 0, "missing": 0, "failed": 0}
    total = len(todo)
    t_start = time.perf_counter()
    mb_total = 0.0
    consecutive_connect = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(remote_job, g, aoi, str(out_root), settings, varmap, block_size,
                            max_blocks, str(index_dir) if index_dir else None, table, channels,
                            str(mirror_dir) if mirror_dir else None): g for g in todo}
        for k, fut in enumerate(as_completed(futs), start=1):
            if consecutive_connect >= MAX_CONSECUTIVE_CONNECT_FAILURES:
                break
            g = futs[fut]
            try:
                r = fut.result()
            except Exception as e:  # worker crashed
                manifest.mark(g.id, "failed", message=f"worker: {e}")
                counts["failed"] += 1
                log.error("[%d/%d] %s worker failed: %s", k, total, g.id, e)
                continue
            if fut.cancelled():
                continue
            manifest.mark(r.granule_id, r.status, r.n_points, r.nbytes, r.seconds, r.message)
            counts[r.status] += 1
            if r.status == "failed" and r.message.startswith("ConnectionError"):
                consecutive_connect += 1
                if consecutive_connect >= MAX_CONSECUTIVE_CONNECT_FAILURES:
                    log.error("%d consecutive connection failures: stopping the run. Check the "
                              "server with `pysgras ls`; rerun the same command to resume.",
                              consecutive_connect)
                    for f in futs:
                        f.cancel()
                    pool.shutdown(wait=False, cancel_futures=True)
            else:
                consecutive_connect = 0
            st = r.stats
            mb_total += st.get("mb_read", 0.0)
            log.info(
                "[%d/%d] %s %s n=%d tracks=%s/%s/%s skip_idx=%s read=%.1f/%.0f MB req=%s %.1f s %s",
                k, total, r.granule_id, r.status, r.n_points, st.get("tracks_used", "-"),
                st.get("tracks_candidate", "-"), st.get("tracks_total", "-"),
                st.get("tracks_skipped_index", "-"), st.get("mb_read", 0),
                st.get("file_mb", 0), st.get("requests", "-"), r.seconds, r.message,
            )
    log.info("finished: %s, %.0f MB transferred in %.0f s", counts, mb_total,
             time.perf_counter() - t_start)
    return counts


def _run_download(todo, aoi, out_root, settings, workers, manifest, varmap, keep_raw,
                  table="points", channels=None):
    work_dir = Path(settings.work_dir)
    queue = deque(todo)
    total = len(queue)
    local_state = threading.local()
    clients: list[SFTPClient] = []
    lock = threading.Lock()

    def _client() -> SFTPClient:
        c = getattr(local_state, "client", None)
        if c is None:
            c = SFTPClient(settings).connect()
            local_state.client = c
            with lock:
                clients.append(c)
        return c

    def _download(g: Granule):
        t0 = time.perf_counter()
        local, size = download_granule(_client(), g, work_dir)
        return g, local, size, time.perf_counter() - t0

    counts = {"done": 0, "empty": 0, "missing": 0, "failed": 0}
    max_inflight = max(2, workers * 2)
    inflight: set[Future] = set()
    owner: dict[Future, Granule] = {}
    n_seen = 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while queue or inflight:
                while queue and len(inflight) < max_inflight:
                    g = queue.popleft()
                    fut = pool.submit(_download, g)
                    owner[fut] = g
                    inflight.add(fut)
                finished, inflight = wait(inflight, return_when=FIRST_COMPLETED)
                for fut in finished:
                    g = owner.pop(fut)
                    n_seen += 1
                    try:
                        g, local, size, t_dl = fut.result()
                    except Exception as e:
                        manifest.mark(g.id, "failed", message=f"download: {e}")
                        counts["failed"] += 1
                        log.error("[%d/%d] %s download failed: %s", n_seen, total, g.id, e)
                        continue
                    if local is None:
                        manifest.mark(g.id, "missing")
                        counts["missing"] += 1
                        continue
                    t0 = time.perf_counter()
                    try:
                        n = process_local(local, g, aoi, out_root, varmap, table, channels)
                        status = "done" if n else "empty"
                        manifest.mark(g.id, status, n, size, t_dl + time.perf_counter() - t0)
                        counts[status] += 1
                        log.info("[%d/%d] %s %s n=%d (%.1f MB, %.1f s)", n_seen, total, g.id,
                                 status, n, size / 1e6, t_dl + time.perf_counter() - t0)
                    except Exception as e:
                        manifest.mark(g.id, "failed", nbytes=size, message=f"process: {e}")
                        counts["failed"] += 1
                        log.error("[%d/%d] %s processing failed: %s", n_seen, total, g.id, e)
                    finally:
                        if not keep_raw:
                            cleanup(local)
    finally:
        for c in clients:
            c.close()
    return counts


UPDATE_RECHECK_DAYS = 7   # days before the newest indexed granule that are checked again


def update_ranges(index_dir: str | Path, sats: tuple[int, ...], today=None,
                  recheck_days: int = UPDATE_RECHECK_DAYS) -> dict[int, tuple[str, str]]:
    """Per satellite: start and end day for an index update, from ``recheck_days`` before its
    newest indexed granule to today (UTC). Rechecking catches granules published late and
    reprocessed files (size change); complete indexes cost only a directory listing."""
    from datetime import timedelta

    import pandas as pd

    from pysgras.access.trackindex import latest_day

    today = pd.Timestamp(today or pd.Timestamp.now(tz="UTC")).date()
    out = {}
    for s in sats:
        last = latest_day(index_dir, f"HG{s}")
        if last is None:
            raise ValueError(f"no index yet for HG{s} in {index_dir}; build it once with "
                             "`pysgras index --start YYYY-MM-DD --end YYYY-MM-DD`")
        out[s] = (str(last - timedelta(days=recheck_days)), str(today))
    return out


def run_index(
    start: str,
    end: str,
    sats: tuple[int, ...] = (1, 2),
    *,
    settings: Settings | None = None,
    workers: int | None = None,
    index_dir: str | Path | None = None,
    varmap=None,
    force: bool = False,
    block_size: int = BLOCK_SIZE,
    max_blocks: int = MAX_BLOCKS,
) -> dict[str, int]:
    """Build complete track indexes for all granules of a period (positions and times only).

    Granules whose index is already complete (same file size) are skipped unless ``force``.
    """
    settings = settings or load_settings()
    workers = workers or settings.workers
    index_dir = str(index_dir or settings.index_dir or "data/index")
    todo = list(granules_between(start, end, sats))
    counts = {"done": 0, "missing": 0, "failed": 0}
    t_start = time.perf_counter()
    log.info("indexing %d granules into %s with %d workers", len(todo), index_dir, workers)
    consecutive_connect = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(index_job, g, settings, index_dir, varmap, block_size, max_blocks,
                            force): g for g in todo}
        for k, fut in enumerate(as_completed(futs), start=1):
            if fut.cancelled():
                continue
            g = futs[fut]
            try:
                r = fut.result()
            except Exception as e:  # worker crashed
                counts["failed"] += 1
                log.error("[%d/%d] %s worker failed: %s", k, len(todo), g.id, e)
                continue
            counts[r.status] = counts.get(r.status, 0) + 1
            if r.status == "failed" and r.message.startswith("ConnectionError"):
                consecutive_connect += 1
                if consecutive_connect >= MAX_CONSECUTIVE_CONNECT_FAILURES:
                    log.error("%d consecutive connection failures: stopping; rerun the same command "
                              "to resume (complete indexes are skipped).", consecutive_connect)
                    for f in futs:
                        f.cancel()
                    pool.shutdown(wait=False, cancel_futures=True)
                    break
            else:
                consecutive_connect = 0
            st = r.stats
            log.info("[%d/%d] %s %s tracks=%d read=%.1f/%.0f MB req=%s %.1f s %s", k, len(todo),
                     r.granule_id, r.status, r.n_points, st.get("mb_read", 0), st.get("file_mb", 0),
                     st.get("requests", "-"), r.seconds, r.message)
    log.info("finished: %s in %.0f s", counts, time.perf_counter() - t_start)
    return counts
