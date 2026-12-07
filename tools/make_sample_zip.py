"""Pack the sample data folder into the zip that ``pysgras sample`` installs.

Writes ``MANIFEST.json`` into the folder, the zip and ``<zip>.sha256``. Usage:

    python tools/make_sample_zip.py --kind synthetic     # data/sample -> data/pysgras-sample-v1.zip
    python tools/make_sample_zip.py --kind real          # data/sample-real -> ...-hydrognss-v1.zip

``--kind real`` marks an archive of HydroGNSS extracts: ``pysgras sample`` installs it only after the
ESA terms are accepted. Such an archive is not public.

At a public release, upload the zip and put its address and checksum into ``pysgras/sample.py``
(``URL``, ``SHA256``).
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from pysgras import sample

SMAP_CITATION = ("ONeill, P., Chan, S., Njoku, E., Jackson, T., Bindlish, R., & Chaubell, J. (2023). SMAP L3 "
                 "Radiometer Global Daily 36 km EASE-Grid Soil Moisture, Version 9 [Dataset]. NASA National "
                 "Snow and Ice Data Center Distributed Active Archive Center. "
                 "https://doi.org/10.5067/4XXOGX0OOW1S")

NOTICE_REAL = """PySGRAS sample data: extracts of HydroGNSS products

1. HydroGNSS data. (c) ESA 2026. Data provided by the European Space Agency (ESA).
   The files under points/, points_l1_lhcp/, products/, ddm/ and raw/ are extracts of HydroGNSS
   products. HydroGNSS data are owned by ESA and distributed by SSTL to registered users
   (https://www.hydrognss.org). Their use is subject to the "Terms and Conditions for the Utilisation
   of ESA's Earth Observation Data" (ESA-EOPG-PDGS-PR-1):
   {terms}
   {copy}
   By installing or using this archive you accept these terms. Pass the archive on only to a recipient
   who accepts them. The source granules are listed in GRANULES.txt.

2. SMAP data. The files under reference/smap/ are a cut of NASA data, openly shared without
   restriction. Cite them as:
   {citation}

3. This archive is not public. The public sample of PySGRAS holds invented values with the same layout
   (pysgras sample).
"""


def label_real(src: Path, terms: Path | None) -> None:
    """NOTICE.txt, GRANULES.txt and a copy of the ESA terms for a folder of HydroGNSS extracts."""
    ids = {f.stem for f in src.rglob("*.parquet") if f.stem.startswith("HG")}
    ids |= {d.name for d in (src / "raw").glob("HG*") if d.is_dir()}
    lines = ["Source granules of this sample (HydroGNSS product granules, 6 hours each)", *sorted(ids)]
    (src / "GRANULES.txt").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    copy = "No copy of the document is in this archive: read it at the address above."
    if terms and terms.is_file() and terms.stat().st_size > 10_000 and terms.read_bytes()[:4] == b"%PDF":
        shutil.copyfile(terms, src / "ESA_TERMS.pdf")
        copy = "A copy of the document is in this archive: ESA_TERMS.pdf."
    elif terms:
        print(f"{terms} is not a PDF file: the notice gives the address only")
    notice = NOTICE_REAL.format(terms=sample.TERMS_URL, copy=copy, citation=SMAP_CITATION)
    (src / "NOTICE.txt").write_bytes(notice.encode("utf-8"))
    print(f"{src.as_posix()}: NOTICE.txt, GRANULES.txt ({len(ids)} granules); {copy}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--kind", required=True, choices=sample.KINDS, help="what the folder holds")
    ap.add_argument("--src", default=None, help="default: data/sample (synthetic) or data/sample-real (real)")
    ap.add_argument("--out", default=None, help="default: the zip name of the kind beside the folder")
    ap.add_argument("--terms", default=None, help="--kind real: PDF of the ESA terms to put into the archive")
    args = ap.parse_args()
    real = args.kind == "real"
    src = Path(args.src) if args.src else (sample.REAL_DEST if real else sample.DEFAULT_DEST)
    name = sample.REAL_ZIP_NAME if real else sample.ZIP_NAME
    out = Path(args.out) if args.out else src.parent / name
    if real:
        label_real(src, Path(args.terms) if args.terms else None)
    r = sample.pack(src, out, args.kind)
    mb, zip_mb = r["bytes"] / 1e6, r["zip_bytes"] / 1e6
    print(f"{out.as_posix()}: {r['files']} files, {mb:.1f} MB, zip {zip_mb:.1f} MB")
    print("sha256", r["sha256"])


if __name__ == "__main__":
    main()
