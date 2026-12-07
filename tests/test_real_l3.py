"""Real-data checks of the L3 readers on local sample files in data/samples/l3 (skipped when absent)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

h5py = pytest.importorskip("h5py")

from pysgras.grid.ease2 import get_grid  # noqa: E402
from pysgras.missions.hydrognss.l3 import l3_products, read_l3  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[1] / "data/samples/l3"
FILES = sorted(p for code in l3_products() for p in SAMPLES.glob(f"{code}/*/L3OP-*.nc"))
pytestmark = [pytest.mark.realdata, pytest.mark.skipif(not FILES, reason=f"no L3 sample in {SAMPLES}")]


@pytest.fixture(scope="module", params=FILES, ids=lambda p: f"{p.parent.parent.name}-{p.parent.name}")
def sample(request):
    st: dict = {}
    return request.param, read_l3(request.param, stats=st), st


def test_varmap(sample):
    path, out, st = sample
    assert st["product"] == path.parent.parent.name and st["varmap_missing"] == []
    assert not st.get("map_mismatch")


def test_values_equal_h5py(sample):
    path, out, st = sample
    with h5py.File(path, "r") as f:
        if st["product"] == "SSM":
            g = f["000000"]
            np.testing.assert_allclose(out["ssm"].to_numpy(dtype=float), g["SoilMoisture"][()] / 100.0,
                                       rtol=1e-6, equal_nan=True)
            m = g["SoilMoistureMap"][()]
            assert len(out) == int(np.isfinite(m).sum())
        elif st["product"] == "FT":
            raw = f["FreezeThawState"][()]
            for code in (1, 3):
                assert int((out["ft_state"].values == code).sum()) == int((raw == code).sum())
            assert int(np.isnan(out["ft_state"].values).sum()) == int((raw == 255).sum())
            q = f["QualityFlag"][()].astype(int)
            qf = [out[k] for k in ("qf_a", "qf_b", "qf_c", "qf_d", "qf_e")]
            rec = (qf[0] + 2 * qf[1] + 8 * qf[2] + 32 * qf[3] + 128 * qf[4]).values
            ok = q != 255
            np.testing.assert_array_equal(rec[ok], q[ok])
        else:
            np.testing.assert_allclose(out["agb"].values, f["L3/AGB"][()], rtol=1e-6, equal_nan=True)
            np.testing.assert_allclose(out["lat"].values, f["Coordinates/Latitudes"][()], atol=1e-9)
            qual = f["Flags/Quality_Flag"][()]
            # the quality flag exists exactly on the cells with AGB
            np.testing.assert_array_equal(np.isfinite(qual), np.isfinite(f["L3/AGB"][()]))
            sp = f["Auxiliary/SPcount"][()]
            med = [np.nanmedian(sp[qual == q]) for q in range(4)]
            assert med == sorted(med, reverse=True)  # product check: Quality_Flag follows SPcount


def test_ssm_cell_from_swapped_offsets(sample):
    """Product check: the cell from the map position (swapped TopLeft attributes) holds the mean position."""
    path, out, st = sample
    if st["product"] != "SSM":
        pytest.skip("SSM only")
    row, col = get_grid("ease2-25km").lonlat_to_rowcol(out["sp_lon"].to_numpy(), out["sp_lat"].to_numpy())
    assert (row == out["ease_row"].to_numpy()).mean() == 1.0
    assert (col == out["ease_col"].to_numpy()).mean() == 1.0


def test_ft_grid_geometry(sample):
    path, out, st = sample
    if st["product"] != "FT":
        pytest.skip("FT only")
    assert dict(out.sizes) == {"y": 720, "x": 720}
    assert float(out["lat"].max()) > 89.8 and float(out["x"][1] - out["x"][0]) == pytest.approx(25000.0)
