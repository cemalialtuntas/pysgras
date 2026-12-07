"""Real-data check: the L1 track index never skips an L2 granule that has rows inside a box.

Uses the mirrored L2 SSM files (``data/raw/HG*_L2-SSM_*``) and the local track index (``data/index``);
skipped when either is absent.
"""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "data/index"
FILES = sorted((ROOT / "data/raw").glob("HG*_L2-SSM_*/L2OP-SSM.nc"))[:12]
pytestmark = [pytest.mark.realdata,
              pytest.mark.skipif(not FILES or not INDEX.is_dir(),
                                 reason="needs mirrored L2 SSM files and the local track index")]


def test_index_never_skips_an_l2_granule_with_rows_in_the_box():
    from pysgras.access import mirror
    from pysgras.missions.hydrognss.l2 import read_l2
    from pysgras.pipeline.products import outside_aoi

    rng = np.random.default_rng(1)
    boxes = []
    for _ in range(40):
        w, h = rng.uniform(2, 25), rng.uniform(2, 15)
        x0, y0 = rng.uniform(-180, 180 - w), rng.uniform(-70, 75 - h)
        boxes.append((x0, y0, x0 + w, y0 + h))
    skipped = indexed = 0
    for f in FILES:
        g = mirror.granule_from_id(f.parent.name)
        if not outside_aoi(INDEX, g, (0.0, 89.0, 1.0, 89.9)):     # polar box: True only with a complete index
            continue
        indexed += 1
        d = read_l2(f)
        lat = np.array(d["sp_lat"], dtype="float64")
        lon = np.array(d["sp_lon"], dtype="float64")
        for b in boxes:
            inside = int(((lat >= b[1]) & (lat <= b[3]) & (lon >= b[0]) & (lon <= b[2])).sum())
            if outside_aoi(INDEX, g, b):
                skipped += 1
                assert inside == 0, f"{f.parent.name}: {inside} rows in {b} although the index skips it"
    if not indexed:
        pytest.skip("no complete track index for the mirrored L2 SSM granules")
    assert skipped > 0
