"""L3 reader tests on small synthetic files that mimic L3OP-SSM, L3OP-FT and L3OP-FB."""

import h5py
import numpy as np
import pytest

from pysgras.missions.hydrognss.l3 import read_l3, select_l3_varmap
from pysgras.testing import DATENUM_2026_08_01 as DN
from pysgras.testing import make_l3_ssm_file as _ssm


def test_registry():
    assert select_l3_varmap("SSM", "3.6") == ("l3_ssm_v1.yaml", True)
    assert select_l3_varmap("SSM", "3.7") == ("l3_ssm_v2.yaml", True)
    assert select_l3_varmap("FB", "L3_OP_v.2.1") == ("l3_fb_v1.yaml", True)


def test_ssm_cells_and_map(tmp_path):
    p = tmp_path / "L3OP-SSM.nc"
    r0, c0, cells = _ssm(p)
    st: dict = {}
    df = read_l3(p, stats=st)
    assert st["product"] == "SSM" and st["varmap"] == "l3_ssm_v2.yaml" and st["varmap_missing"] == []
    assert df["ease_row"].tolist() == [r0 + r for r, _, _ in cells]
    assert df["ease_col"].tolist() == [c0 + c for _, c, _ in cells]
    np.testing.assert_allclose(df["ssm"].to_numpy(dtype=float), [0.20, 0.35, 0.10], rtol=1e-6)
    assert df["uncertainty_db"].isna().all() and df["sat_id"].iloc[0] == "HG1,HG2"
    assert df["granule_id"].iloc[0] == "L3-SSM_20260801"
    assert df["l1_low_quality"].tolist() == [False, True, False] and df["aux_no_dynamic"].tolist()[1]
    ds = read_l3(p, as_map=True)
    assert dict(ds.sizes) == {"row": 3, "col": 4}
    assert float(ds["ssm"].sel(row=r0 + 1, col=c0 + 3)) == pytest.approx(0.35)


def test_ft_grid(tmp_path):
    p = tmp_path / "L3OP-FT.nc"
    x = np.array([-25000.0, 0.0, 25000.0])
    with h5py.File(p, "w") as f:
        f.attrs["L3 ProcessorName"] = "HydroGNSS L3 Soil freeze and thaw processor"
        f.attrs["L3 ProcessorVersion"] = "v6.2.0"
        f.attrs["Satellites"] = np.array([1, 2])
        f.attrs["InputStartDataset"] = "2026-07\\31\\H00"
        f.attrs["InputEndDataset"] = "2026-08\\01\\H18"
        f["x"], f["y"] = x, x[::-1]
        f["date"] = np.array([int(DN)], dtype="uint32")
        st = np.array([[1, 3, 255], [255, 1, 1], [3, 3, 255]], dtype="uint8")
        for v in ("FreezeThawState", "FreezeThawStateChannelL5E5"):
            d = f.create_dataset(v, data=st)
            d.attrs["fill_value"] = np.uint8(255)
        q = np.full((3, 3), 0b11101111, dtype="uint8")
        q[0, 2] = 255
        for v in ("QualityFlag", "QualityFlagChannelL5E5"):
            f[v] = q
        for v in ("dnum", "dnumChannelL5E5"):
            f[v] = np.ones((3, 3), dtype="uint8")
    s: dict = {}
    ds = read_l3(p, stats=s)
    assert s["product"] == "FT" and s["varmap_missing"] == [] and ds.attrs["granule_id"] == "L3-FT_20260801"
    assert int(np.isnan(ds["ft_state"].values).sum()) == 3 and float(ds["ft_state"][0, 1]) == 3.0
    assert ds["ft_state"].attrs["flag_meanings"] == "thaw reserved frozen"
    assert float(ds["lat"][1, 1]) == pytest.approx(90.0)
    assert float(ds["qf_a"][0, 0]) == 1 and float(ds["qf_d"][0, 0]) == 3 and np.isnan(float(ds["qf_a"][0, 2]))


def test_fb_grid(tmp_path):
    p = tmp_path / "L3OP-FB.nc"
    with h5py.File(p, "w") as f:
        f.attrs["L2_ProcessorName"] = "Forest Biomass Processor"
        f.attrs["L3_ProcessorVersion"] = "L3_OP_v.2.1"
        f.attrs["FirstTimeStamp"] = "04-May-2026"
        f.attrs["LastTimeStamp"] = "31-Oct-2026"
        lat, lon = np.meshgrid([10.0, 0.0], [20.0, 21.0, 22.0], indexing="ij")
        f["Coordinates/Latitudes"], f["Coordinates/Longitudes"] = lat, lon
        f["L3/AGB"] = np.array([[100.0, np.nan, 50.0], [np.nan, np.nan, 80.0]])
        f["Auxiliary/LandCover"] = np.full((2, 3), 50.0)
        f["Auxiliary/SPcount"] = np.full((2, 3), 3.0)
        f["Flags/Quality_Flag"] = np.array([[0.0, 3.0, 0.0], [2.0, np.nan, 1.0]])
        f["Flags/Accuracy_Flag"] = np.zeros((2, 3))
        f["Flags/Uncertainty_Flag"] = np.zeros((2, 3))
    s: dict = {}
    ds = read_l3(p, stats=s)
    assert s["product"] == "FB" and ds.attrs["granule_id"] == "L3-FB_202610"
    assert "agb_valid" not in ds and s["warnings"] and "flag_meanings" not in ds["quality"].attrs
    assert float(ds["quality"][1, 0]) == 2.0 and np.isnan(float(ds["quality"][1, 1]))
    assert dict(read_l3(p, bbox=(20.5, -1, 22.5, 1)).sizes) == {"row": 1, "col": 2}
