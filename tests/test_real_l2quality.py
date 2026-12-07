"""L2 quality presets on the local L2 samples (data/samples/l2; skipped when absent)."""

from pathlib import Path

import numpy as np
import pytest

from pysgras.filters.l2quality import apply_l2, report_l2, ssm_cells
from pysgras.missions.hydrognss.l2 import read_l2

S = Path(__file__).resolve().parents[1] / "data/samples/l2"
pytestmark = [pytest.mark.realdata, pytest.mark.skipif(not S.exists(), reason="no L2 samples")]


def _files(product, name):
    return sorted(S.glob(f"{product}/*/{name}"))


@pytest.mark.parametrize("path", _files("SI", "L2OP_SI.nc"), ids=lambda p: p.parent.name)
def test_si_default(path):
    df = read_l2(path)
    kept = apply_l2(df)
    v = str(df["product_version"].iloc[0])
    if v.startswith("3.1"):
        assert len(kept) == 0                      # 3.1.x: no row with a good SI quality flag
    else:
        assert 0 < len(kept) < df["water_flag"].notna().sum()
        assert (kept["si_bad"] == False).all() and (kept["psr_peak_offset"] <= 3).all()  # noqa: E712


@pytest.mark.parametrize("path", _files("SI", "L2OP_SI.nc"), ids=lambda p: p.parent.name)
def test_si_high_default(path):
    df = read_l2(path, table="high", drop_empty=True)
    if str(df["product_version"].iloc[0]).startswith("3.1"):
        with pytest.warns(UserWarning, match="every row rejected"):
            assert len(apply_l2(df)) == 0          # no coherent quality flag in 3.1.x
    else:
        kept = apply_l2(df)
        assert 0 < len(kept) < len(df) and (kept["si_bad"] == False).all()  # noqa: E712


@pytest.mark.parametrize("path", _files("FB", "L2OP-FB.nc"), ids=lambda p: p.parent.name)
def test_fb_default(path):
    df = read_l2(path)
    assert len(apply_l2(df)) == int(df["agb"].notna().sum())


@pytest.mark.parametrize("path", _files("SWS", "L2OP_SWS.nc"), ids=lambda p: p.parent.name)
def test_sws_presets(path):
    df = read_l2(path)
    passed = int(df["qc_pass"].fillna(False).sum())
    assert len(apply_l2(df, "wind")) == passed
    assert len(apply_l2(df, "sea_ice")) == passed  # sea ice is given on every QC-passed row


@pytest.mark.parametrize("path", _files("SSM", "L2OP-SSM.nc"), ids=lambda p: p.parent.name)
def test_ssm_cells_and_default(path):
    df = read_l2(path, drop_empty=True)
    cells = ssm_cells(df[df["refl_lhcp_db"].notna()])
    assert (cells.groupby(["track_id", "ease_row", "ease_col"]).size() == 1).all()
    assert cells["n_rows"].sum() == int(df["refl_lhcp_db"].notna().sum())
    rep = report_l2(df).set_index("criterion")
    assert rep.loc["total", "n_rejected"] >= rep.loc["require:ssm", "n_rejected"]
    kept = apply_l2(df)
    assert kept["ssm"].notna().all() and not kept["q_clip_max"].fillna(False).any()
    if "HG1_20260801_H06" in str(path):
        assert len(cells) == 1294                  # notes 11: SSM cells with reflectivity
    assert np.isfinite(cells["cell_lat"]).all()
