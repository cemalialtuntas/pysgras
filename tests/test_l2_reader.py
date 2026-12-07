"""L2 reader tests on synthetic files that mimic the real L2OP-SSM and L2OP-FT structure."""

import h5py
import numpy as np
import pandas as pd
import pytest

from pysgras.missions.hydrognss.l2 import (
    KEY_COLUMNS,
    detect_product,
    granule_id_from_attrs,
    read_l2,
    select_l2_varmap,
)
from pysgras.testing import DATENUM_2026_08_01 as DN
from pysgras.testing import make_l2_ft_file as _ft
from pysgras.testing import make_l2_si_file as _si
from pysgras.testing import make_l2_ssm_file as _ssm


def test_registry_selection():
    assert select_l2_varmap("SSM", "3.4") == ("l2_ssm_v1.yaml", True)
    assert select_l2_varmap("SSM", "3.6") == ("l2_ssm_v1.yaml", True)
    assert select_l2_varmap("SSM", "3.7") == ("l2_ssm_v2.yaml", True)
    assert select_l2_varmap("SSM", "4.1")[1] is False
    assert select_l2_varmap("FT", "v6.1.2") == ("l2_ft_v1.yaml", True)
    assert detect_product(None, "data/x/L2OP-SSM.nc") == "SSM"
    assert detect_product(None, "L2OP-FT.nc") == "FT"


def test_ssm_v1(tmp_path):
    p = tmp_path / "L2OP-SSM.nc"
    _ssm(p, "3.6")
    st: dict = {}
    df = read_l2(p, stats=st)
    assert st["product"] == "SSM" and st["varmap"] == "l2_ssm_v1.yaml" and st["varmap_missing"] == []
    assert list(df.columns[: len(KEY_COLUMNS)]) == list(KEY_COLUMNS)
    assert len(df) == 10 and st["tracks_read"] == 2
    assert df["granule_id"].iloc[0] == "HG1_L2-SSM_20260801_H06"
    assert (df["sat_id"] == "HG1").all() and (df["l1_version"] == "1.4.4.1").all()
    ssm = df["ssm"].iloc[:4].to_numpy(dtype=float)
    np.testing.assert_allclose(ssm, [0.10, np.nan, 0.25, 0.50], rtol=1e-6)
    assert df["sp_lon"].iloc[3] == pytest.approx(-179.0)
    assert df["gnss_system"].tolist()[:1] == ["GPS"] and df["gnss_system"].iloc[-1] == "Galileo"
    assert df["time"].iloc[0] == pd.Timestamp("2026-08-01T06:00:00Z")
    assert df["q_any"].tolist()[:5] == [True, False, True, True, False]
    assert df["alg_single_pol"].tolist()[:5] == [True, False, False, False, False]
    assert df["alg_dual_freq"].tolist()[:5] == [False, False, True, False, False]
    assert df["q_clip_min"].tolist()[:5] == [False, False, False, True, False]
    assert str(df["n_sp_lhcp"].dtype) == "Int16" and str(df["ssm_quality"].dtype) == "UInt32"


def test_ssm_v2_fill_and_drop_empty(tmp_path):
    p = tmp_path / "L2OP-SSM.nc"
    _ssm(p, "3.7")
    st: dict = {}
    df = read_l2(p, stats=st, drop_empty=True)
    assert st["varmap"] == "l2_ssm_v2.yaml" and st["varmap_missing"] == []
    assert st["dropped_empty"] == 4 and len(df) == 6
    assert df["ssm_quality"].isna().sum() == 0
    full = read_l2(p)
    assert full["ssm_quality"].isna().sum() == 4 and full["q_any"].isna().sum() == 4
    for col in ("l1_low_quality", "aux_no_dynamic"):
        s = full[col].iloc[:3]
        assert bool(s.iloc[0]) is False
        assert pd.isna(s.iloc[1]) and bool(s.iloc[2]) is True


def test_bbox(tmp_path):
    p = tmp_path / "L2OP-SSM.nc"
    _ssm(p)
    st: dict = {}
    df = read_l2(p, bbox=(29.0, 38.0, 33.0, 41.0), stats=st)
    assert st["tracks_read"] == 1 and len(df) == 4 and df["sp_lat"].between(38, 41).all()


def test_ft_codes_optional(tmp_path):
    p = tmp_path / "L2OP-FT.nc"
    _ft(p)
    st: dict = {}
    df = read_l2(p, stats=st)
    assert st["product"] == "FT" and st["varmap_missing"] == []
    assert df["granule_id"].iloc[0] == "HG2_L2-FT_20261001_H00"
    s = df["ft_state"].iloc[:4]
    assert s.iloc[0] == "thaw" and s.iloc[1] == "frozen" and pd.isna(s.iloc[2]) and s.iloc[3] == "code_7"
    assert st["unknown_codes"] == {"ft_state": [7]}
    assert df["ft_state_l5"].iloc[4:].isna().all()          # track without L5
    assert df["low_snr_l5"].iloc[4:].isna().all()
    assert df["low_quality"].tolist()[:4] == [False, True, True, False]
    dropped = read_l2(p, drop_empty=True)
    assert len(dropped) == 7  # track 0 row 2 has L5 state, track 1 row 2 has none


def test_granule_id_from_attrs(tmp_path):
    p = tmp_path / "x.nc"
    with h5py.File(p, "w") as f:
        f.attrs["FileIDCode"] = "2026-06\\15\\H18"
        assert granule_id_from_attrs(f, ["FileIDCode"], "SI", "HG2") == "HG2_L2-SI_20260615_H18"


def test_si_low_high(tmp_path):
    p = tmp_path / "L2OP_SI.nc"
    _si(p)
    st: dict = {}
    low = read_l2(p, stats=st)
    assert st["table"] == "l2_si_low" and st["varmap"] == "l2_si_low_v2.yaml" and st["varmap_missing"] == []
    assert len(low) == 6 and st["empty_vars"] == {"water_flag": 1, "water_prob": 1, "si_bad": 1}
    assert low["gnss_system"].tolist() == ["GPS"] * 3 + ["Galileo"] * 3 and low["prn"].iloc[3] == 11
    assert bool(low["water_flag"].iloc[1]) and pd.isna(low["water_flag"].iloc[2])
    assert pd.isna(low["water_prob"].iloc[2]) and low["water_prob"].iloc[1] == pytest.approx(0.9)
    assert not bool(low["water_good"].iloc[0]) and pd.isna(low["water_good"].iloc[1])  # bad quality -> NA
    assert low["psr_peak_offset"].tolist()[:3] == [0, 1, 3]
    sth: dict = {}
    high = read_l2(p, table="high", stats=sth)
    assert sth["varmap"] == "l2_si_high_v2.yaml" and sth["bad_position"] == 2 and len(high) == 6
    assert bool(high["water_good"].iloc[0]) and pd.isna(high["water_good"].iloc[1])
    with pytest.raises(ValueError):
        read_l2(p, table="medium")


def test_si_v1_warning(tmp_path):
    p = tmp_path / "L2OP_SI.nc"
    _si(p, "3.1.7.0")
    st: dict = {}
    read_l2(p, stats=st)
    assert st["varmap"] == "l2_si_low_v1.yaml" and st["warnings"]


def test_fb_versions(tmp_path):
    for version, qual, labels in (("v.1.6", [0, 1, 1], ["good", "bad", "bad"]),
                                  ("v.2.1", [0, 3, 4], ["valid", "non_forest", "invalid_l1b"])):
        p = tmp_path / f"{version}" / "L2OP-FB.nc"
        p.parent.mkdir()
        with h5py.File(p, "w") as f:
            f.attrs["L2_ProcessorName"] = "Forest Biomass Processor"
            f.attrs["L2_ProcessorVersion"] = version
            f.attrs["SourceNumber"] = 1
            f.attrs["FileIDCode"] = "2026-08\\01\\H06"
            g = f.create_group("000000")
            g["SpecularPointLatitudes"] = np.array([1.0, 2.0, 3.0])
            g["SpecularPointLongitudes"] = np.array([1.0, 2.0, 3.0])
            g["OnBoardLatitudes"] = np.array([1.0, 2.0, 3.0])
            g["OnBoardLongitudes"] = np.array([1.0, 2.0, 3.0])
            g["IntegrationMidPointTime"] = DN + np.arange(3) / 86400.0
            g["AGB"] = np.array([120.0, np.nan, np.nan])
            g["LandCover"] = np.array([50.0, 200.0, 50.0])
            g["Quality_Flag"] = np.array(qual, dtype="f8")
            g["Accuracy_Flag"] = np.array([0.0, 2.0, 2.0])
            g["Uncertainty_Flag"] = np.array([0.0, 3.0, 0.0])
            g["AGBsize"] = np.zeros(3, dtype="f4")
        st: dict = {}
        df = read_l2(p, stats=st)
        assert df["product"].iloc[0] == "FB" and st["varmap_missing"] == []
        assert df["quality"].astype(object).tolist() == labels
        assert df["agb_valid"].tolist() == [True, False, False]
        if version.startswith("v.2"):
            assert st["unknown_codes"] == {"uncertainty": [3]} and df["accuracy"].iloc[1] == "not_valid"


def test_sws_track_and_channels(tmp_path):
    p = tmp_path / "L2OP_SWS.nc"
    with h5py.File(p, "w") as f:
        f.attrs["Name"] = "NOC HydroGNSS L2-SWS"
        f.attrs["L2_ProcessorVersion"] = "OP Beta Release 9 - v0.39"
        f.attrs["SourceNumber"] = 1
        f.attrs["FileIDCode"] = "2026-08\\01\\H06"
        g = f.create_group("000000")
        g["SpecularPointLat"] = np.array([50.0, 51.0, -9999.0], dtype="f4")
        g["SpecularPointLat"].attrs["_FillValue"] = np.float32(-9999.0)
        g["SpecularPointLon"] = np.array([5.0, 6.0, 7.0], dtype="f4")
        g["IntegrationMidPointTime"] = DN + np.arange(3) / 86400.0
        for grp in (g, g.create_group("Channel0/Incoherent"), g.create_group("Channel2/Incoherent")):
            grp["U10"] = np.array([5.5, -9999.0, -9999.0], dtype="f4")
            grp["SI"] = np.array([0, 1, -99], dtype="i1")
            grp["QC_pass_flag"] = np.array([1, 0, 0], dtype="i1")
    st: dict = {}
    df = read_l2(p, stats=st)
    assert len(df) == 2 and df["u10"].iloc[0] == pytest.approx(5.5) and np.isnan(df["u10"].iloc[1])
    assert bool(df["sea_ice"].iloc[1]) and pd.isna(df["sea_ice_qc"].iloc[1])
    assert not bool(df["sea_ice_qc"].iloc[0])
    ch = read_l2(p, channels=True)
    assert sorted(ch["channel"].unique()) == [0, 2] and len(ch) == 4
    with pytest.raises(ValueError):
        read_l2(p, product="FT", channels=True)  # FT has no channel groups
