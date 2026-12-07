"""Real-data check: L2 rows of HG1 2026-08-01 H06 join one to one to the local L1 granule."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
L1 = ROOT / "data/raw/HG1_L1_20260801_H06/metadata_L1_merged.nc"
L2 = {"SSM": "L2OP-SSM.nc", "FT": "L2OP-FT.nc", "SI": "L2OP_SI.nc", "FB": "L2OP-FB.nc", "SWS": "L2OP_SWS.nc"}
SAMPLES = {k: ROOT / f"data/samples/l2/{k}/HG1_20260801_H06/{v}" for k, v in L2.items()}
pytestmark = [pytest.mark.realdata,
              pytest.mark.skipif(not L1.exists() or not all(p.exists() for p in SAMPLES.values()),
                                 reason="needs the local L1 and L2 files of HG1 2026-08-01 H06")]


@pytest.fixture(scope="module")
def l1():
    from pysgras.missions.hydrognss.l1 import read_l1_metadata

    return read_l1_metadata(L1, granule_id="HG1_L1_20260801_H06", sat_id="HG1")


@pytest.mark.parametrize("product", list(L2))
def test_every_l2_row_has_an_l1_epoch(l1, product):
    from pysgras.analysis.join import join_l2
    from pysgras.missions.hydrognss.l2 import read_l2

    l2 = read_l2(SAMPLES[product])
    st: dict = {}
    out = join_l2(l1, l2, stats=st)
    p = st["prefix"]
    epochs = l1.drop_duplicates(["track_id", "time"])
    hit = out[out[f"{p}matched"]].drop_duplicates(["track_id", "time"])
    assert len(hit) == len(l2)                                   # every L2 row found
    assert np.nanmax(out[f"{p}dist_km"]) < 0.01                   # same position (float32 in SI, SWS)
    if product != "SSM":
        assert len(hit) == len(epochs)                           # and every L1 epoch has an L2 row
