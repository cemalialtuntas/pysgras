"""Timing benchmark of the main access paths (for the software paper and for users).

Each run is one CSV row. Cases:

  local_index : build the complete track index of a local ``metadata_L1_merged.nc``
  local_read  : read a local file for an AOI, without and with the track index
  query       : track index query over a whole index directory (no data file is opened)
  remote_read : read the same granules in place over SFTP, without and with the track index
  download    : download the whole metadata file (the alternative to reading in place)
  remote_ddm  : read the first k DDMs of one track in place, with the metadata terms (power counts)

AOIs are squares of the given side lengths (degrees) around one centre, plus the global box.
Every timed remote run uses a fresh SFTP session; the connection time is in ``message``
(``connect_s``) and not in ``seconds``. An environment file (``<out>.json``) records versions,
CPU, block and request sizes and the SFTP round-trip time. The remote cases need the SFTP
settings (``pysgras.toml``).
"""

from __future__ import annotations

import copy
import csv
import json
import os
import platform
import statistics
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from pysgras import __version__
from pysgras.access import mirror, trackindex
from pysgras.access.catalog import Granule
from pysgras.missions.hydrognss.l1 import build_track_index, read_l1_metadata

__all__ = ["run", "summarize"]

CENTER = (75.0, 20.0)          # lon, lat; dense HG1 coverage in the 03-09 UTC granules
SIZES = (2.0, 10.0, 20.0, 40.0)
DEFAULT_REMOTE = ("HG1_L1_20260615_H06", "HG1_L1_20260801_H06")  # L1Merge 1.4.3.2 and 1.4.4.1
CASES = ("local", "query", "remote", "download", "ddm")
DDM_COUNTS = (1, 5)
DDM_AOI_DEG = 10.0

FIELDS = ["case", "mode", "granule_id", "version", "file_mb", "aoi", "aoi_deg", "repeat", "seconds",
          "n_points", "n_items", "tracks_total", "tracks_candidate", "tracks_used",
          "tracks_skipped_index", "requests", "mb_read", "status", "message"]



def _is_l1(item) -> bool:
    return isinstance(item, Granule) and item.product == "L1"


def granule_from_id(gid: str) -> Granule:
    """``HG1_L1_20260801_H06`` -> Granule; ``ValueError`` for any other name."""
    g = mirror.granule_from_id(gid)
    if not _is_l1(g):
        raise ValueError(f"not an L1 granule id: {gid}")
    return g


def aoi_boxes(center=CENTER, sizes=SIZES, include_global: bool = True) -> list[tuple[str, float, tuple]]:
    """[(name, side in deg, bbox)] for squares around ``center`` (lon, lat), plus the global box."""
    lon, lat = (float(v) for v in center)
    out = []
    for s in sizes:
        h = float(s) / 2
        if lon - h < -180 or lon + h > 180:
            raise ValueError(f"box of {s} deg around lon {lon} crosses the antimeridian")
        bbox = (lon - h, max(lat - h, -90.0), lon + h, min(lat + h, 90.0))
        out.append((f"box{float(s):g}", float(s), bbox))
    if include_global:
        out.append(("global", 360.0, (-180.0, -90.0, 180.0, 90.0)))
    return out


def _modes(repeat: int) -> tuple[str, str]:
    # alternate the order so that warm caches do not always favour the same mode
    return ("noindex", "index") if repeat % 2 else ("index", "noindex")


def _track_stats(st: dict) -> dict:
    return {k: st.get(k, "") for k in ("tracks_total", "tracks_candidate", "tracks_used",
                                       "tracks_skipped_index")}


def _version(st: dict) -> str:
    return str((st.get("granule_attrs") or {}).get("L1Merge_ProcessorVersion", ""))


class Recorder:
    """Appends rows to the CSV as they are measured (partial results survive an interruption)."""

    def __init__(self, path: str | Path, echo: bool = True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists() or self.path.stat().st_size == 0
        self._fh = open(self.path, "a", newline="", encoding="utf-8")  # noqa: SIM115
        self._w = csv.DictWriter(self._fh, FIELDS, extrasaction="ignore")
        if new:
            self._w.writeheader()
        self.rows: list[dict] = []
        self.echo = echo

    def add(self, **row) -> dict:
        row.setdefault("status", "done")
        if isinstance(row.get("seconds"), float):
            row["seconds"] = round(row["seconds"], 3)
        if isinstance(row.get("file_mb"), float):
            row["file_mb"] = round(row["file_mb"], 1)
        row = {k: row.get(k, "") for k in FIELDS}
        self._w.writerow(row)
        self._fh.flush()
        self.rows.append(row)
        if self.echo:
            print(f"{row['case']:<12s} {row['mode']:<8s} {row['granule_id']:<20s} {row['aoi']:<7s} "
                  f"r{row['repeat']} {row['seconds']!s:>9s} s  points={row['n_points']} "
                  f"items={row['n_items']} req={row['requests']} MB={row['mb_read']} {row['status']}",
                  flush=True)
        return row

    def close(self) -> None:
        self._fh.close()


# ------------------------------------------------------------------ local --
def local_files(paths=None) -> list[Path]:
    if paths:
        return [Path(p) for p in paths]
    return sorted(Path("data/raw").glob("*/metadata_L1_merged.nc"))


def run_local(rec: Recorder, files, boxes, repeat: int = 3) -> None:
    for path in files:
        path = Path(path)
        gid, mb = path.parent.name, path.stat().st_size / 1e6
        entries: dict = {}
        version = ""
        for r in range(1, repeat + 1):
            t0 = time.perf_counter()
            entries, meta = build_track_index(path)
            version = meta.get("L1Merge_ProcessorVersion", "")
            rec.add(case="local_index", mode="full", granule_id=gid, version=version, file_mb=mb,
                    repeat=r, seconds=time.perf_counter() - t0, n_items=len(entries))
        for name, deg, bbox in boxes:
            for r in range(1, repeat + 1):
                for mode in _modes(r):
                    st: dict = {}
                    idx = copy.deepcopy(entries) if mode == "index" else None
                    t0 = time.perf_counter()
                    df = read_l1_metadata(path, bbox=bbox, granule_id=gid, stats=st, index=idx)
                    rec.add(case="local_read", mode=mode, granule_id=gid, version=_version(st) or version,
                            file_mb=mb, aoi=name, aoi_deg=deg, repeat=r,
                            seconds=time.perf_counter() - t0, n_points=len(df), **_track_stats(st))


# ------------------------------------------------------------------ query --
def run_query(rec: Recorder, index_dir, boxes, repeat: int = 3) -> None:
    n_files = len(list(Path(index_dir).glob("*/*/*.parquet")))
    if not n_files:
        rec.add(case="query", mode="index", granule_id="all", status="skipped",
                message=f"no index files in {index_dir}")
        return
    for name, deg, bbox in boxes:
        for r in range(1, repeat + 1):
            t0 = time.perf_counter()
            q = trackindex.query(index_dir, bbox)
            dt = time.perf_counter() - t0
            hit = int(q["granule_id"].nunique()) if len(q) else 0
            rec.add(case="query", mode="index", granule_id="all", aoi=name, aoi_deg=deg, repeat=r,
                    seconds=dt, n_items=len(q), message=f"index_files={n_files} granules_hit={hit}")


# ----------------------------------------------------------------- remote --
def _rtt_ms(client, path: str, n: int = 7) -> float:
    ts = []
    for _ in range(n):
        t0 = time.perf_counter()
        client.size(path)
        ts.append(time.perf_counter() - t0)
    return round(statistics.median(ts) * 1000, 1)


def _copy_index(index_dir, granule: Granule, dest: Path) -> str:
    """Copy one granule index into ``dest`` (the benchmark never writes to the user's index)."""
    if not index_dir:
        return "none"
    src = trackindex.index_path(index_dir, granule)
    if not src.exists():
        return "none"
    dst = trackindex.index_path(dest, granule)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes())
    got = trackindex.load(dst)
    return "complete" if got is not None and trackindex.is_complete(*got) else "partial"


def _ddm_track(index_dir, granule: Granule, bbox):
    """Track id of the longest indexed track that may cross ``bbox`` (None if there is none)."""
    got = trackindex.load(trackindex.index_path(index_dir, granule)) if index_dir else None
    if got is None:
        return None
    cand = [e for e in got[0].values() if trackindex.may_hit(e, bbox) and e.get("t_start") is not None]
    if not cand:
        return None
    e = max(cand, key=lambda x: x.get("n_valid") or x.get("n") or 0)
    return int(e["track_id"])


@contextmanager
def _session(settings):
    """A fresh SFTP session per timed run, so runs do not inherit the state of earlier ones.

    Yields (client, connect seconds); the connection time is not part of the timed run.
    """
    from pysgras.access.sftp import SFTPClient

    t0 = time.perf_counter()
    c = SFTPClient(settings).connect()
    try:
        yield c, time.perf_counter() - t0
    finally:
        c.close()


def run_remote(rec: Recorder, settings, gids, boxes, repeat: int = 1, index_dir="data/index",
               cases=CASES, ddm_counts=DDM_COUNTS, ddm_box=None) -> dict:
    """Remote cases, one fresh SFTP session per timed run (and one per granule for the file
    listing). Returns environment details (round-trip and connection time).
    """
    from pysgras.filters.spatial import AOI
    from pysgras.pipeline.extract import read_remote_ddms, read_remote_granule, remote_metadata_path

    env: dict = {}
    granules = [granule_from_id(g) for g in gids]
    with tempfile.TemporaryDirectory(prefix="pysgras_bench_") as td:
        for g in granules:
            with _session(settings) as (c, t_conn):
                path, size = remote_metadata_path(c, g)
                if path is not None and "rtt_ms" not in env:
                    env["rtt_ms"], env["connect_s"] = _rtt_ms(c, path), round(t_conn, 1)
            if path is None:
                rec.add(case="remote_read", granule_id=g.id, status="missing")
                continue
            if "remote" in cases:
                state = _copy_index(index_dir, g, Path(td) / "index")
                for name, deg, bbox in boxes:
                    for r in range(1, repeat + 1):
                        for mode in _modes(r):
                            st: dict = {}
                            with _session(settings) as (cr, t_conn):
                                t0 = time.perf_counter()
                                try:
                                    df = read_remote_granule(cr, g, AOI.from_bbox(bbox, name), stats=st,
                                                             index_dir=str(Path(td) / "index")
                                                             if mode == "index" else None)
                                    n, status = len(df), "done"
                                    msg = f"index={state} " if mode == "index" else ""
                                    msg += f"connect_s={t_conn:.1f}"
                                except Exception as e:  # keep going; the row records the failure
                                    n, status, msg = "", "failed", f"{type(e).__name__}: {e}"
                                dt = time.perf_counter() - t0
                            rec.add(case="remote_read", mode=mode, granule_id=g.id, version=_version(st),
                                    file_mb=size / 1e6, aoi=name, aoi_deg=deg, repeat=r,
                                    seconds=dt, n_points=n, **_track_stats(st),
                                    requests=st.get("requests", ""), mb_read=st.get("mb_read", ""),
                                    status=status, message=msg)
            if "download" in cases:
                for r in range(1, repeat + 1):
                    local = Path(td) / "dl" / g.id / "metadata_L1_merged.nc"
                    with _session(settings) as (cr, t_conn):
                        t0 = time.perf_counter()
                        try:
                            cr.download(path, local)
                            status, msg = "done", ""
                        except Exception as e:
                            status, msg = "failed", f"{type(e).__name__}: {e}"
                        dt = time.perf_counter() - t0
                    rec.add(case="download", mode="full", granule_id=g.id, file_mb=size / 1e6, repeat=r,
                            seconds=dt, mb_read=round(size / 1e6, 2), status=status,
                            message=msg or f"MB_per_s={size / 1e6 / dt:.2f} connect_s={t_conn:.1f}")
                    for p in (local, local.with_name(local.name + ".part")):
                        if p.exists():
                            p.unlink()
        if "ddm" in cases and granules:
            g = granules[-1]
            box = ddm_box or aoi_boxes(CENTER, (DDM_AOI_DEG,), False)[0][2]
            pick = _ddm_track(index_dir, g, box)
            if pick is None:
                rec.add(case="remote_ddm", granule_id=g.id, status="skipped",
                        message="no indexed track in the DDM box")
            else:
                tid = pick
                for k in ddm_counts:
                    for r in range(1, repeat + 1):
                        with _session(settings) as (cr, t_conn):
                            t0 = time.perf_counter()
                            try:
                                d, cnt = read_remote_ddms(cr, g, tid, 0, None, max_n=k)
                                n = len(d.time)
                                status = "done" if n else "empty"
                                req = cnt.get("requests", 0) + cnt.get("meta_requests", 0)
                                mb = round(cnt.get("mb_read", 0) + cnt.get("meta_mb_read", 0), 2)
                                msg = (f"track={tid} channel=0 ddm_file_mb={cnt.get('file_mb', '')} "
                                       f"connect_s={t_conn:.1f}")
                            except Exception as e:
                                n, status, req, mb = "", "failed", "", ""
                                msg = f"track={tid} {type(e).__name__}: {e}"
                            rec.add(case="remote_ddm", mode=f"k{k}", granule_id=g.id, repeat=r,
                                    seconds=time.perf_counter() - t0, n_items=n, requests=req,
                                    mb_read=mb, status=status, message=msg)
    return env


# ------------------------------------------------------------ environment --
def environment(settings=None) -> dict:
    import h5py
    import numpy
    import pyarrow

    d = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pysgras": __version__,
         "python": platform.python_version(), "platform": platform.platform(),
         "machine": platform.machine(), "processor": platform.processor(), "cpu_count": os.cpu_count(),
         "h5py": h5py.__version__, "hdf5": h5py.version.hdf5_version, "numpy": numpy.__version__,
         "pandas": pd.__version__, "pyarrow": pyarrow.__version__}
    if settings is not None:
        from pysgras.pipeline.extract import BLOCK_SIZE, MAX_BLOCKS

        d.update(sftp_host=settings.sftp_host, sftp_request_kb=settings.sftp_request_kb,
                 block_kb=BLOCK_SIZE >> 10, max_blocks=MAX_BLOCKS)
    return d


def summarize(rows) -> pd.DataFrame:
    """Median seconds (and points, MB) per case, mode, granule and AOI."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df[df["status"] == "done"].copy()
    for c in ("seconds", "n_points", "n_items", "mb_read", "requests"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    keys = ["case", "mode", "granule_id", "aoi"]
    return (df.groupby(keys, sort=False)
              .agg(runs=("seconds", "size"), seconds=("seconds", "median"), points=("n_points", "median"),
                   items=("n_items", "median"), requests=("requests", "median"), mb=("mb_read", "median"))
              .reset_index())


def run(out: str | Path | None = None, local=None, remote=None, index_dir="data/index",
        center=CENTER, sizes=SIZES, repeat: int = 3, repeat_remote: int = 1, cases=CASES,
        ddm_counts=DDM_COUNTS, settings=None) -> Path:
    """Run the selected cases; write ``out`` (CSV) and ``out`` with suffix .json (environment)."""
    if out is None:
        out = Path("benchmarks/results") / f"bench_{datetime.now():%Y%m%d_%H%M}.csv"
    out = Path(out)
    boxes = aoi_boxes(center, sizes)
    rec = Recorder(out)
    env = environment(settings if any(c in cases for c in ("remote", "download", "ddm")) else None)
    env.update(center=list(center), sizes=list(sizes), repeat=repeat, repeat_remote=repeat_remote,
               cases=list(cases), index_dir=str(index_dir))
    try:
        files = local_files(local) if "local" in cases or remote is None else []
        if "local" in cases:
            run_local(rec, files, boxes, repeat)
        if "query" in cases:
            run_query(rec, index_dir, boxes, repeat)
        if any(c in cases for c in ("remote", "download", "ddm")):
            if settings is None:
                from pysgras.config import load_settings

                settings = load_settings()
                env.update(environment(settings))
            local_ids = [f.parent.name for f in files if _is_l1(mirror.granule_from_id(f.parent.name))]
            gids = list(remote) if remote else (local_ids or list(DEFAULT_REMOTE))
            env["remote_granules"] = gids
            env.update(run_remote(rec, settings, gids, boxes, repeat_remote, index_dir, cases, ddm_counts,
                                  aoi_boxes(center, (DDM_AOI_DEG,), False)[0][2]))
    finally:
        rec.close()
        out.with_suffix(".json").write_text(json.dumps(env, indent=2, default=str), encoding="utf-8")
    return out
