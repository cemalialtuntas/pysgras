"""Build the PySGRAS sample data set from local extraction folders.

The sample holds what the example notebooks read, so they run without a HydroGNSS account:

    points/            L1 points of one day over Australia, every signal and polarization
    points_l1_lhcp/    L1 points of the month over Australia, GPS L1 LHCP rows only
    products/l2_ssm/   L2 surface soil moisture of the month over Australia
    reference/smap/    SMAP L3 soil moisture cut to the same box
    ddm/               delay-Doppler maps of three specular points (open ocean, inland water, dry land)
    raw/               reduced raw L1 metadata and DDM files of one granule (tools/make_sample_raw.py)

The inputs are folders written by ``pysgras extract``, ``pysgras extract --product l2-ssm`` and
``pysgras ref smap`` (see examples/02), and DDM cut-outs saved as .npz. Usage:

    python tools/make_sample.py --area data/maps_aus_2026 --ddm data/case_ssm_2026/ddm --day 2026-10-17
"""

# ruff: noqa: E501  (the README table below has long lines)
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

README = """# PySGRAS sample data

Extracted from HydroGNSS products for the example notebooks of PySGRAS.

| Folder | Content |
|---|---|
| `points/` | HydroGNSS L1 specular points of {day} over Australia (box 112 E to 154 E, 44 S to 10 S), all signals and polarizations |
| `points_l1_lhcp/` | HydroGNSS L1 specular points of {month} over the same box, GPS L1 LHCP only |
| `products/l2_ssm/` | HydroGNSS L2 surface soil moisture of {month} over the same box |
| `reference/smap/` | SMAP L3 soil moisture (SPL3SMP, 36 km) of {month} cut to the same box |
| `ddm/` | delay-Doppler maps of three specular points (open ocean, inland water, dry land) |
| `raw/` | reduced copies of one raw L1 granule: the metadata file with the tracks crossing the box and the delay-Doppler map file with one track (`tools/make_sample_raw.py`) |

The tables are Parquet files as `pysgras extract` and `pysgras ref` write them.

HydroGNSS data are owned by ESA and distributed by SSTL to registered users (https://www.hydrognss.org).
SMAP data are from NASA (NSIDC DAAC). Cite the data providers when you use these files.
"""


def copy_tree(src: Path, dst: Path, pattern: str) -> tuple[int, int]:
    n = size = 0
    for f in sorted(src.rglob(pattern)):
        out = dst / f.relative_to(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, out)
        n += 1
        size += out.stat().st_size
    return n, size


def filtered_copy(src: Path, dst: Path, signal: str, pol: str) -> tuple[int, int, int]:
    n = rows = size = 0
    for f in sorted(src.rglob("*.parquet")):
        table = pq.read_table(f)
        keep = table.filter(pc.and_(pc.equal(table["signal"], signal), pc.equal(table["pol"], pol)))
        if keep.num_rows == 0:
            continue
        out = dst / f.relative_to(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(keep, out, compression="zstd")     # schema metadata (granule attributes) is kept
        n += 1
        rows += keep.num_rows
        size += out.stat().st_size
    return n, rows, size


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--area", required=True, help="folder with points/, products/l2_ssm/ and reference/smap/")
    ap.add_argument("--ddm", required=True, help="folder with ddm_ocean.npz, ddm_strong.npz and ddm_weak.npz")
    ap.add_argument("--day", required=True, help="day of the full point table, YYYY-MM-DD")
    ap.add_argument("--out", default="data/sample")
    args = ap.parse_args()
    area, out = Path(args.area), Path(args.out)
    stamp = args.day.replace("-", "")

    n, size = copy_tree(area / "points", out / "points", f"*_L1_{stamp}_H*.parquet")
    print(f"points: {n} granules of {args.day}, {size / 1e6:.1f} MB")
    n, rows, size = filtered_copy(area / "points", out / "points_l1_lhcp", "L1", "LHCP")
    print(f"points_l1_lhcp: {n} granules, {rows} rows, {size / 1e6:.1f} MB")
    n, size = copy_tree(area / "products" / "l2_ssm", out / "products" / "l2_ssm", "*.parquet")
    print(f"products/l2_ssm: {n} granules, {size / 1e6:.1f} MB")
    n, size = copy_tree(area / "reference" / "smap", out / "reference" / "smap", "*.parquet")
    print(f"reference/smap: {n} files, {size / 1e6:.1f} MB")
    (out / "ddm").mkdir(parents=True, exist_ok=True)
    for name, label in (("ocean", "open_ocean"), ("strong", "inland_water"), ("weak", "dry_land")):
        shutil.copyfile(Path(args.ddm) / f"ddm_{name}.npz", out / "ddm" / f"ddm_{label}.npz")
    print("ddm: 3 files")
    (out / "README.md").write_text(README.format(day=args.day, month=args.day[:7]), encoding="utf-8")
    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"sample in {out.as_posix()}: {total / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
