"""Build the synthetic sample data set of the examples.

The archive has the folders, file names and columns of the sample with HydroGNSS extracts, so the example
notebooks run on either. Every HydroGNSS-like value in it is invented by ``pysgras.testing``; nothing is taken
from a HydroGNSS file. The steps are those of a real run:

1. ``simulate_points`` invents the Level 1 points of the month over the box (two satellites, coasts and
   lakes from Natural Earth).
2. The points of every granule are written as Level 1 files, and the simulated soil moisture as Level 2
   files, into a mirror folder.
3. ``run_extract`` and ``run_product_extract`` read the mirror and write the tables, as for real products.
4. One granule is kept as raw files with the delay-Doppler maps of one track, three maps are stored for the
   map example, and the SMAP cut (real NASA data) is copied.

    python tools/make_synthetic_sample.py                       # data/sample and data/pysgras-sample-v1.zip

Needs the plot extra (cartopy finds or downloads the Natural Earth files) or ``--ocean`` and ``--lakes``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from pysgras import sample
from pysgras.config import Settings
from pysgras.filters import AOI
from pysgras.missions.hydrognss import read_ddms
from pysgras.pipeline import run_extract, run_product_extract
from pysgras.plot import ddm_arrays
from pysgras.testing import (
    simulate_ddms,
    simulate_points,
    simulate_ssm,
    write_ddm_file,
    write_l1_file,
    write_l2_ssm_file,
)

sys.path.insert(0, str(Path(__file__).parent))
from make_sample import copy_tree, filtered_copy  # noqa: E402
from make_sample_zip import SMAP_CITATION  # noqa: E402

BOX = (112.0, -44.0, 154.0, -10.0)
GRANULE, TRACK = "HG1_L1_20261017_H00", 149          # the granule kept as raw files and its coast track


README = """# PySGRAS sample data (synthetic)

**The HydroGNSS-like values in this archive are invented.** They were written by `pysgras.testing`
(`tools/make_synthetic_sample.py`, seed {seed}) with a simple model and round numbers. They are not
measurements and say nothing about the Earth or about the instrument. Use them to run the examples and to try
the package. Files and tables carry the product version `synthetic-1`.

The layout is that of the sample with HydroGNSS extracts, so the example notebooks run on either.

| Folder | Content |
|---|---|
| `points/` | simulated L1 points of {day} over Australia (112 E to 154 E, 44 S to 10 S), all signals |
| `points_l1_lhcp/` | simulated L1 points of {month} over the same box, L1 LHCP only |
| `products/l2_ssm/` | simulated L2 surface soil moisture of {month} over the same box |
| `reference/smap/` | **real data**: SMAP L3 soil moisture (SPL3SMP, 36 km) of {month}, same box |
| `ddm/` | simulated delay-Doppler maps of three specular points (open ocean, inland water, dry land) |
| `raw/` | one simulated L1 granule as raw files: the metadata file and the map file of one track |

Coasts and lakes are those of Natural Earth (public domain, naturalearthdata.com). The tables are Parquet
files written by `pysgras extract` from the simulated product files.

SMAP data: {citation}

Account holders get the same tables from real HydroGNSS products with the commands of
`examples/02_access_and_extraction.ipynb`.
"""

NOTICE = """PySGRAS synthetic sample data

1. Simulated data. All files except those under reference/smap/ hold values invented by the PySGRAS
   package (module pysgras.testing). They are released with the package under the MIT licence.
   They are not HydroGNSS data and not measurements.

2. SMAP data. The files under reference/smap/ are a cut of real NASA data, openly shared without
   restriction. Cite them as:
   {citation}

3. Coasts and lakes used by the simulation: Natural Earth, public domain.
"""


def natural_earth(ocean: str | None, lakes: str | None):
    """Sea and lake polygons around the box as two shapely geometries (the second may be None)."""
    import shapefile
    import shapely
    from shapely.geometry import box, shape

    def find(given, name):
        if given:
            return given
        from cartopy.io import shapereader

        return shapereader.natural_earth(resolution="50m", category="physical", name=name)

    window = box(BOX[0] - 6, BOX[1] - 6, BOX[2] + 6, BOX[3] + 6)

    def union(path):
        geoms = [shape(s.__geo_interface__) for s in shapefile.Reader(str(path)).shapes()]
        parts = [g.buffer(0).intersection(window) for g in geoms if g.intersects(window)]
        merged = shapely.unary_union(parts) if parts else None
        if merged is not None:
            shapely.prepare(merged)
        return merged

    sea = union(find(ocean, "ocean"))
    try:
        water = union(find(lakes, "lakes"))
    except Exception as e:  # noqa: BLE001  (no lake file and no download: the build goes on without lakes)
        print(f"lakes not used: {type(e).__name__}: {e}")
        water = None
    return sea, water


def surface_function(sea, water):
    import shapely

    def surface(lat, lon):
        lat, lon = np.broadcast_arrays(np.asarray(lat, dtype="float64"), np.asarray(lon, dtype="float64"))
        kind = np.where(shapely.contains_xy(sea, lon, lat), 0, 1)
        if water is not None:
            kind = np.where(shapely.contains_xy(water, lon, lat), 2, kind)
        return kind

    return surface


def coast_track(points: pd.DataFrame) -> int:
    """Track of GRANULE with the most points on both sides of a coast (front end 0, inside the box)."""
    g = points[(points["granule_id"] == GRANULE) & (points["channel"] == 0) & inside(points)]
    sea = (g["land_type"] == 210) & (g["coherency"] == 0)
    by_track = g["track_id"]
    score = pd.concat([sea.groupby(by_track).sum(), (~sea).groupby(by_track).sum()], axis=1).min(axis=1)
    if score.empty or score.max() < 40:
        raise SystemExit(f"no track of {GRANULE} crosses a coast with 40 points on each side: "
                         "try another --seed")
    return int(score.idxmax())


def inside(points: pd.DataFrame) -> pd.Series:
    return points["sp_lat"].between(BOX[1], BOX[3]) & points["sp_lon"].between(BOX[0], BOX[2])


def pick(rows: pd.DataFrame, share: float = 0.5) -> pd.DataFrame:
    """The row at a share of the rows sorted by SNR (0.5: the median)."""
    order = np.argsort(rows["snr"].to_numpy())
    return rows.iloc[[int(order[min(int(len(rows) * share), len(rows) - 1)])]]


def save_map(path: Path, row: pd.DataFrame, work: Path, seed: int) -> None:
    """One simulated map through the map file and the reader, stored as the arrays of the map example."""
    ddm, scaling = simulate_ddms(row, seed=seed)
    tid, ch = int(row["track_id"].iloc[0]), int(row["channel"].iloc[0])
    work.mkdir(parents=True, exist_ok=True)
    write_ddm_file(work / "DDMs.nc", row, ddm)
    write_l1_file(work / "metadata_L1_merged.nc", row, ddm_scaling={(tid, ch): scaling})
    maps = read_ddms(str(work / "DDMs.nc"), tid, ch, metadata=str(work / "metadata_L1_merged.nc"))
    r = row.iloc[0]
    meta = {"granule_id": str(r["granule_id"]), "track_id": tid, "channel": ch, "sp_lat": float(r["sp_lat"]),
            "sp_lon": float(r["sp_lon"]), "snr": float(r["snr"]), "reflectivity": float(r["reflectivity"]),
            "antenna_gain_db": float(r["antenna_gain_db"]), "inc_angle": float(r["inc_angle"]),
            "land_type": int(r["land_type"]), "time": r["time"].strftime("%Y-%m-%dT%H:%M:%S.%f"),
            "requests": 0, "mb": 0.0, "synthetic": True}
    np.savez(path, **ddm_arrays(maps, 0), meta=json.dumps(meta))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(sample.DEFAULT_DEST))
    ap.add_argument("--zip", default=None, help=f"default: <parent of out>/{sample.ZIP_NAME}")
    ap.add_argument("--work", default="scratch/synthetic_build", help="folder of the simulated product files")
    ap.add_argument("--smap", default=str(sample.REAL_DEST / "reference" / "smap"),
                    help="folder of the SMAP cut")
    ap.add_argument("--start", default="2026-10-01")
    ap.add_argument("--end", default="2026-10-31")
    ap.add_argument("--day", default="2026-10-17", help="day of the table with all signals")
    ap.add_argument("--slots", type=int, default=2, help="reflections followed at a time by one satellite")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--ocean", default=None, help="Natural Earth ocean shapefile (default: found by cartopy)")
    ap.add_argument("--lakes", default=None, help="Natural Earth lakes shapefile (default: found by cartopy)")
    args = ap.parse_args()
    out, work = Path(args.out), Path(args.work)
    if out.exists() and sample.kind(out) == "real":
        raise SystemExit(f"{out} holds a sample of real data: move it to {sample.REAL_DEST} or give --out")
    for folder in (out, work):
        if folder.exists():
            shutil.rmtree(folder)
    t0 = time.perf_counter()

    surface = surface_function(*natural_earth(args.ocean, args.lakes))
    sim = simulate_points(BOX, args.start, args.end, slots=args.slots, seed=args.seed, surface=surface,
                          clip=False)
    best = coast_track(sim)
    own = (sim["granule_id"] == GRANULE)
    ids = sim["track_id"].to_numpy().copy()
    ids[(own & (sim["track_id"] == best)).to_numpy()] = TRACK
    ids[(own & (sim["track_id"] == TRACK)).to_numpy()] = best
    sim["track_id"] = ids.astype("int32")
    print(f"simulated {len(sim)} rows, {sim['granule_id'].nunique()} granules "
          f"({time.perf_counter() - t0:.0f} s)")

    mirror = work / "raw"
    for gid, g in sim.groupby("granule_id", observed=True, sort=True):
        folder = mirror / str(gid)
        folder.mkdir(parents=True)
        scaling = None
        if gid == GRANULE:
            track = g[(g["track_id"] == TRACK) & (g["channel"] == 0)].sort_values("time")
            ddm, values = simulate_ddms(track, seed=args.seed)
            write_ddm_file(folder / "DDMs.nc", track, ddm)
            scaling = {(TRACK, 0): values}
        write_l1_file(folder / "metadata_L1_merged.nc", g, ddm_scaling=scaling)
    box = sim[inside(sim)]
    ssm = simulate_ssm(box, seed=args.seed)
    for gid, g in ssm.groupby("granule_id", sort=True):
        (mirror / str(gid)).mkdir(parents=True)
        write_l2_ssm_file(mirror / str(gid) / "L2OP-SSM.nc", g)
    print(f"product files written to {mirror.as_posix()} ({time.perf_counter() - t0:.0f} s)")

    settings = Settings(mirror_dir=str(mirror), index_dir="", workers=1)
    aoi = AOI.from_bbox(BOX)
    counts = run_extract(args.start, args.end, aoi, work / "points", (1, 2), settings=settings, mode="local",
                         index_dir=None)
    print("extract:", counts)
    counts = run_product_extract("l2-ssm", args.start, args.end, aoi, out / "products", (1, 2),
                                 settings=settings, download=False, mirror_dir=mirror, index_dir=None)
    print("extract l2-ssm:", counts)
    stamp = args.day.replace("-", "")
    n, size = copy_tree(work / "points", out / "points", f"*_L1_{stamp}_H*.parquet")
    print(f"points: {n} granules of {args.day}, {size / 1e6:.1f} MB")
    n, rows, size = filtered_copy(work / "points", out / "points_l1_lhcp", "L1", "LHCP")
    print(f"points_l1_lhcp: {n} granules, {rows} rows, {size / 1e6:.1f} MB")

    (out / "raw" / GRANULE).mkdir(parents=True)
    for name in ("metadata_L1_merged.nc", "DDMs.nc"):
        shutil.copyfile(mirror / GRANULE / name, out / "raw" / GRANULE / name)
    (out / "ddm").mkdir()
    first = box[box["channel"] == 0]
    water = first["land_type"] == 210
    lake = first[first["coherency"] == 1]
    if lake.empty:                                    # no lake under a track: a land point taken as one
        lake = pick(first[~water]).assign(land_type=np.uint32(210), coherency=np.int16(1),
                                          snr=np.float32(17.0))
    dry = first[~water & first["land_type"].isin([200, 120])]
    if dry.empty:
        dry = first[~water].nsmallest(max(len(first) // 20, 1), "reflectivity")
    ocean = first[water & (first["coherency"] == 0) & (first["coast_km"] > 200)]
    examples = (("open_ocean", ocean, 0.9), ("inland_water", lake, 0.5), ("dry_land", dry, 0.9))
    for label, rows, share in examples:                # clear maps: high SNR for the sea and for dry land
        save_map(out / "ddm" / f"ddm_{label}.npz", pick(rows, share), work / "one_map", args.seed)
    n, size = copy_tree(Path(args.smap), out / "reference" / "smap", "*.parquet")
    if n == 0:
        raise SystemExit(f"no SMAP files in {args.smap}: give --smap")
    print(f"reference/smap: {n} files (real data), {size / 1e6:.1f} MB")
    text = {"seed": args.seed, "day": args.day, "month": args.day[:7], "citation": SMAP_CITATION}
    (out / "README.md").write_bytes(README.format(**text).encode("utf-8"))
    (out / "NOTICE.txt").write_bytes(NOTICE.format(**text).encode("utf-8"))

    target = Path(args.zip) if args.zip else out.parent / sample.ZIP_NAME
    r = sample.pack(out, target, kind="synthetic")
    print(f"{target.as_posix()}: {r['files']} files, {r['bytes'] / 1e6:.1f} MB, "
          f"zip {r['zip_bytes'] / 1e6:.1f} MB ({time.perf_counter() - t0:.0f} s)")
    print("sha256", r["sha256"])


if __name__ == "__main__":
    main()
