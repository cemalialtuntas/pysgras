"""L1a calibration readers (direct-signal power, blackbody) on synthetic files with the real layout."""

import numpy as np
import pytest

from pysgras.missions.hydrognss import calibration as cal
from pysgras.testing import make_blackbody_file as _blackbody
from pysgras.testing import make_direct_signal_file as _direct


def test_direct_signal(tmp_path):
    p = tmp_path / "directSignalPowerL5E5.nc"
    _direct(p)
    st: dict = {}
    df = cal.read_direct_signal(p, stats=st)
    assert cal.file_kind(p) == "direct" and len(df) == 8 and df["time"].is_monotonic_increasing
    assert set(df["signal"]) == {"L5"} and list(df["gnss_system"][:2]) == ["GPS", "Galileo"]
    assert df["ant_temp_k"].iloc[0] == 800.0 and df["temp_zenith_lna_c"].dtype == np.float32
    assert st["optional_present"] == ["tx_modified_yaw"] and "sys_gain_db" in st["missing"]
    assert "ReceiverPositionX" not in df
    assert "ReceiverPositionX" in cal.read_direct_signal(p, all_vars=True)
    sub = cal.read_direct_signal(p, start="2026-08-01 01:00:02", prns=[7])
    assert len(sub) == 4
    p2 = tmp_path / "old.nc"
    _direct(p2, optional=False)
    assert "tx_modified_yaw" not in cal.read_direct_signal(p2)


def test_blackbody(tmp_path):
    p = tmp_path / "blackbodyZenithL1E1.nc"
    _blackbody(p, fe=4)
    st: dict = {}
    df = cal.read_blackbody(p, stats=st)
    assert cal.file_kind(p) == "blackbody" and st["events"] == 2
    assert list(df["event"]) == [0, 0, 0, 0, 1, 1, 1, 1]
    assert set(df["front_end_name"]) == {"ZenithL1E1"} and (df["bb_type"] == df["front_end"]).all()
    ddm, t = cal.read_blackbody_ddms(p)
    assert ddm.shape == (8, 20, 52) and ddm.dtype == np.float32 and len(t) == 8
    np.testing.assert_allclose(ddm.mean(axis=(1, 2)), df["noise_whole_ddm"], rtol=1e-5)
    np.testing.assert_allclose(ddm.max(axis=(1, 2)), 18000.0, rtol=1e-6)
    _blackbody(tmp_path / "blackbodyNadirL1E1LHCP.nc", fe=0)
    both = cal.read_blackbody_dir(tmp_path)
    assert len(both) == 16 and set(both["file"]) == {"blackbodyZenithL1E1.nc", "blackbodyNadirL1E1LHCP.nc"}
    with pytest.raises(ValueError):
        cal.read_direct_signal(p)
