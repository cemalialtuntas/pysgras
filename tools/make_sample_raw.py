"""Reduced copies of one raw HydroGNSS L1 granule for the sample data set.

The L1 metadata file keeps all root datasets and attributes and only the track groups that cross a box; the
DDM file keeps only the given tracks (all channels). The kept objects are copied unchanged, so the readers of
PySGRAS see the same structure as in the full files. The files are read in place on the server (only the kept
groups are transferred) or from a local folder (``--local``). Usage:

    python tools/make_sample_raw.py --granule HG1_L1_20261017_H00 --ddm-tracks 149
    python tools/make_sample_raw.py --granule HG1_L1_20261017_H00 --ddm-tracks 149 \\
        --local data/raw/HG1_L1_20261017_H00

The output goes to ``<out>/<granule>/metadata_L1_merged.nc`` and ``DDMs.nc``, the layout of the local
mirror, so ``pysgras read``, ``pysgras inspect`` and ``pysgras extract --mode local`` work on it.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import h5py

BOX = (112.0, -44.0, 154.0, -10.0)       # the box of the sample data
FILES = {"l1_metadata": "metadata_L1_merged.nc", "ddm": "DDMs.nc"}


def _addr(obj) -> int:
    return h5py.h5o.get_info(obj.id).addr


def _is_scale(obj) -> bool:
    cls = obj.attrs.get("CLASS")
    if isinstance(cls, bytes):
        cls = cls.decode()
    return cls == "DIMENSION_SCALE"


def scale_map(src: h5py.File, names: list[str]) -> dict[str, list[list[str]]]:
    """Dataset name -> per axis the names of its dimension scales, for the kept top-level objects.

    Scales are matched by object address; asking HDF5 for the name of a reference searches the whole file
    and takes about 0.4 s per reference."""
    scales: dict[int, str] = {}
    users: list[h5py.Dataset] = []

    def visit(obj) -> None:
        if not isinstance(obj, h5py.Dataset):
            return
        if _is_scale(obj):
            scales[_addr(obj)] = obj.name
        if "DIMENSION_LIST" in obj.attrs:
            users.append(obj)

    for k in names:
        obj = src[k]
        visit(obj)
        if isinstance(obj, h5py.Group):
            obj.visititems(lambda _n, o: visit(o))
    return {o.name: [[scales.get(_addr(src[r])) for r in axis] for axis in o.attrs["DIMENSION_LIST"]]
            for o in users}


def subset(src: h5py.File, dst_path: Path, keep_groups: set[str], note: str) -> dict:
    """Copy the root attributes, the root datasets and the kept track groups of ``src`` to ``dst_path``.

    ``h5py`` copies object references unchanged, so the dimension-scale links of the copy would point into
    the source file; they are removed and attached again inside the copy."""
    groups = [k for k in src if isinstance(src[k], h5py.Group)]
    names = [k for k in src if k not in groups or k in keep_groups]
    missing = sorted(keep_groups - set(groups))
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(dst_path, "w") as dst:
        for k, v in src.attrs.items():
            dst.attrs[k] = v
        dst.attrs["pysgras_subset"] = note
        for k in names:
            src.copy(src[k], dst, name=k)
        dims = scale_map(src, names)

        def clean(_name, obj) -> None:
            for a in ("DIMENSION_LIST", "REFERENCE_LIST"):
                if a in obj.attrs:
                    del obj.attrs[a]

        dst.visititems(clean)
        n_links = 0
        for ds, axes in dims.items():
            for i, scales in enumerate(axes):
                for sc in scales:
                    if sc is None or sc == ds or sc not in dst:
                        continue
                    if not h5py.h5ds.is_scale(dst[sc].id):
                        dst[sc].make_scale()
                    dst[ds].dims[i].attach_scale(dst[sc])
                    n_links += 1
    return {"groups": len([k for k in names if k in groups]), "of": len(groups), "missing": missing,
            "dimension links": n_links, "MB": dst_path.stat().st_size / 1e6}


def crossing_tracks(index_dir: Path, granule_id: str, bbox) -> set[str]:
    from pysgras.access.trackindex import query

    df = query(index_dir, bbox, sat_id=granule_id.split("_")[0])
    if df.empty:
        return set()
    return set(df.loc[df["granule_id"] == granule_id, "group"].astype(str))


def main() -> None:
    from pysgras.access.mirror import granule_from_id
    from pysgras.config import load_settings

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--granule", required=True, help="L1 granule id, e.g. HG1_L1_20261017_H00")
    ap.add_argument("--bbox", type=float, nargs=4, default=list(BOX),
                    metavar=("LON0", "LAT0", "LON1", "LAT1"))
    ap.add_argument("--tracks", nargs="+", default=None,
                    help="track groups to keep in the metadata file (default: those crossing the box)")
    ap.add_argument("--ddm-tracks", type=int, nargs="+", required=True,
                    help="track ids to keep in the DDM file")
    ap.add_argument("--local", default=None, help="folder with the full files (default: read the server)")
    ap.add_argument("--index-dir", default=None, help="track index (default from the config)")
    ap.add_argument("--out", default="data/sample/raw")
    args = ap.parse_args()

    settings = load_settings()
    granule = granule_from_id(args.granule)
    bbox = tuple(args.bbox)
    if args.tracks:
        tracks = {f"{int(t):06d}" for t in args.tracks}
    else:
        index_dir = Path(args.index_dir or settings.index_dir or "data/index")
        tracks = crossing_tracks(index_dir, args.granule, bbox)
        if not tracks:
            raise SystemExit(f"no indexed track of {args.granule} crosses {bbox}: give --tracks")
    ddm_tracks = {f"{t:06d}" for t in args.ddm_tracks}
    box = ", ".join(f"{x:g}" for x in bbox)
    note_l1 = (f"reduced copy made with PySGRAS: root datasets and the {len(tracks)} track groups crossing "
               f"the box ({box}) of {args.granule}")
    kept = ", ".join(sorted(ddm_tracks))
    note_ddm = f"reduced copy made with PySGRAS: track groups {kept} of {args.granule}"
    plans = {"l1_metadata": (tracks, note_l1), "ddm": (ddm_tracks, note_ddm)}
    out_dir = Path(args.out) / args.granule

    if args.local:
        for kind, (keep, note) in plans.items():
            t0 = time.perf_counter()
            with h5py.File(Path(args.local) / FILES[kind], "r") as src:
                r = subset(src, out_dir / FILES[kind], keep, note)
            print(f"{FILES[kind]}: {r}, {time.perf_counter() - t0:.0f} s")
        return

    from pysgras.access.remotefile import BlockCacheFile
    from pysgras.access.sftp import SFTPClient
    from pysgras.pipeline.extract import remote_metadata_path

    with SFTPClient(settings) as client:
        for kind, (keep, note) in plans.items():
            t0 = time.perf_counter()
            path, size = remote_metadata_path(client, granule, kind=kind)
            if path is None:
                raise SystemExit(f"no {kind} file in {granule.remote_dir}")
            cf = BlockCacheFile(client.open(path), 256 << 10, size=size)
            try:
                with h5py.File(cf, "r") as src:
                    r = subset(src, out_dir / FILES[kind], keep, note)
            finally:
                cf.close()
            print(f"{FILES[kind]}: {r}; {size / 1e6:.0f} MB on the server, {cf.n_bytes / 1e6:.1f} MB read, "
                  f"{time.perf_counter() - t0:.0f} s")
    print("written to", out_dir.as_posix())


if __name__ == "__main__":
    main()
