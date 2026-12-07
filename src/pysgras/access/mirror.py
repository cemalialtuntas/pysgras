"""Local mirror: downloaded granule files reused instead of the server.

Layout ``<mirror_dir>/<granule_id>/<file name>``, the same as ``pysgras get --out data/raw``, so
earlier downloads are already part of the mirror. L2 files sit in product granule folders
(``HG1_L2-SSM_20260801_H06``), L3 files in ``L3-SSM_20261001`` (daily) or ``L3-FB_202610``
(monthly). ``pysgras mirror`` fills it for a period and a set of file kinds; ``extract`` reads
mirrored files locally (``--mode local`` uses only the mirror and never connects to the server).
"""

from __future__ import annotations

import fnmatch
import logging
import re
import time
from pathlib import Path

import pandas as pd

from pysgras.access.catalog import Granule, L3Item, find_file
from pysgras.missions.hydrognss import layout

__all__ = ["fetch", "find_local", "granule_from_id", "KIND_GROUPS", "local_granules", "status"]

log = logging.getLogger(__name__)

# Groups of file kinds (layout.FILE_PATTERNS keys) accepted by ``fetch``.
KIND_GROUPS = {
    "calibration": ["direct_l1", "direct_l5", "bb_nadir_l1_lhcp", "bb_nadir_l1_rhcp", "bb_nadir_l5_lhcp",
                    "bb_nadir_l5_rhcp", "bb_zenith_l1", "bb_zenith_l5"],
    "l1": ["l1_metadata"],
    "l2": ["l2_ssm", "l2_ft", "l2_si", "l2_fb", "l2_sws"],
    "l3": ["l3_ssm", "l3_ft", "l3_fb"],
}
"""Groups of file kinds for ``pysgras mirror --kinds`` (``l1``, ``calibration``, ``l2``, ...)."""
# Server product of each file kind (L1 kinds live in the L1 granule folders)
KIND_PRODUCT = {"l2_ssm": "L2-SSM", "l2_ft": "L2-FT", "l2_si": "L2-SI", "l2_fb": "L2-FB", "l2_sws": "L2-SWS",
                "l3_ssm": "L3-SSM", "l3_ft": "L3-FT", "l3_fb": "L3-FB"}
_GID = re.compile(r"^HG(\d)_(L1|L2-[A-Z]+)_(\d{8})_H(\d{2})$")
_L3ID = re.compile(r"^(L3-(?:SSM|FT|FB))_(\d{8}|\d{6})$")


def kind_product(kind: str) -> str:
    """Server product ('L1', 'L2-SSM', 'L3-FT', ...) of a file kind."""
    return KIND_PRODUCT.get(kind, "L1")


def expand_kinds(kinds) -> list[str]:
    out: list[str] = []
    for k in kinds:
        k = k if k in KIND_GROUPS or k in layout.FILE_PATTERNS else k.replace("-", "_").lower()
        for kk in KIND_GROUPS.get(k, [k]):
            if kk not in layout.FILE_PATTERNS:
                raise ValueError(f"unknown file kind {kk!r}; known: {sorted(layout.FILE_PATTERNS)} "
                                 f"and groups {sorted(KIND_GROUPS)}")
            if kk not in out:
                out.append(kk)
    return out


def granule_dir(mirror_dir: str | Path, granule: Granule) -> Path:
    return Path(mirror_dir) / granule.id


def find_local(mirror_dir: str | Path | None, granule: Granule, kind: str = "l1_metadata") -> Path | None:
    """Mirrored file of one kind, or None (partial downloads ``*.part`` are ignored)."""
    if not mirror_dir:
        return None
    d = granule_dir(mirror_dir, granule)
    if not d.is_dir():
        return None
    names = [p.name for p in d.iterdir() if p.is_file() and p.stat().st_size > 0]
    for pat in layout.FILE_PATTERNS[kind]:
        hits = sorted(n for n in names if fnmatch.fnmatch(n, pat))
        if hits:
            return d / hits[0]
    return None


def granule_from_id(gid: str) -> Granule | L3Item | None:
    """Granule (L1, L2) or L3 item from a mirror folder name; None for other names."""
    m = _GID.match(gid)
    if m:
        return Granule(pd.Timestamp(m.group(3)).date(), int(m.group(4)), int(m.group(1)), m.group(2))
    m = _L3ID.match(gid)
    if m:
        s = m.group(2)
        day = pd.Timestamp(s if len(s) == 8 else s + "01").date()
        return L3Item(day, m.group(1))
    return None


def local_granules(mirror_dir: str | Path, kind: str = "l1_metadata") -> list[Granule]:
    """Granules with a mirrored file of ``kind``, sorted by id."""
    root = Path(mirror_dir)
    if not root.is_dir():
        return []
    out = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        g = granule_from_id(d.name)
        if g is not None and find_local(root, g, kind) is not None:
            out.append(g)
    return out


def fetch(client, granule: Granule, kinds, mirror_dir: str | Path, progress: bool = False) -> list[dict]:
    """Download the missing files of one granule. A local file of the server size is kept.

    Returns one record per kind: status ``present``, ``downloaded``, ``missing`` (not on the
    server) or ``failed``, with size and seconds.
    """
    kinds = expand_kinds(kinds)
    try:
        entries = client.listdir_attr(granule.remote_dir)
    except FileNotFoundError:
        return [{"granule_id": granule.id, "kind": k, "status": "missing", "mb": 0.0, "seconds": 0.0}
                for k in kinds]
    names = [e[0] for e in entries if not e[2]]
    sizes = {e[0]: e[1] for e in entries}
    out = []
    for k in kinds:
        rec = {"granule_id": granule.id, "kind": k, "status": "missing", "mb": 0.0, "seconds": 0.0}
        name = find_file(names, k)
        if name is None:
            out.append(rec)
            continue
        local = granule_dir(mirror_dir, granule) / name
        rec["mb"] = round(sizes[name] / 1e6, 2)
        if local.exists() and local.stat().st_size == sizes[name]:
            rec["status"] = "present"
            out.append(rec)
            continue
        t0 = time.perf_counter()
        try:
            client.download(f"{granule.remote_dir}/{name}", local, progress=progress)
            rec["status"] = "downloaded"
        except Exception as e:  # keep going; the partial file resumes next time
            rec["status"] = "failed"
            rec["message"] = f"{type(e).__name__}: {e}"
            log.warning("mirror %s %s failed: %s", granule.id, k, e)
        rec["seconds"] = round(time.perf_counter() - t0, 1)
        out.append(rec)
    return out


def status(mirror_dir: str | Path) -> pd.DataFrame:
    """One row per mirrored granule: number of files, MB, and which kinds are present."""
    root = Path(mirror_dir)
    rows = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        g = granule_from_id(d.name)
        if g is None:
            continue
        files = [p for p in d.iterdir() if p.is_file() and not p.name.endswith(".part")]
        kinds = [k for k in layout.FILE_PATTERNS if k != "blackbody" and find_local(root, g, k)]
        rows.append({"granule_id": d.name, "product": g.product, "files": len(files),
                     "mb": round(sum(p.stat().st_size for p in files) / 1e6, 1),
                     "l1_metadata": "l1_metadata" in kinds,
                     "calibration": sum(k in kinds for k in KIND_GROUPS["calibration"]),
                     "other": ",".join(k for k in kinds if k != "l1_metadata"
                                       and k not in KIND_GROUPS["calibration"])})
    return pd.DataFrame(rows)
