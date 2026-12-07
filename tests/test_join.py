"""Join of L2 tables to L1 points (synthetic tables)."""

import numpy as np
import pandas as pd
import pytest

from pysgras.analysis.join import granule_key, join_l2, join_products


def _l1():
    t0 = pd.Timestamp("2026-08-01T06:00:00Z")
    rows = []
    for track in (0, 1):
        for k in range(3):
            for ch, sig in ((0, "L1"), (2, "L5")):
                rows.append({"time": t0 + pd.Timedelta(seconds=k + 10 * track), "sat_id": "HG1",
                             "granule_id": "HG1_L1_20260801_H06", "track_id": track, "channel": ch,
                             "signal": sig, "sp_lat": 40.0 + k * 0.1, "sp_lon": 30.0 + track,
                             "reflectivity": -20.0 + k})
    return pd.DataFrame(rows)


def _l2(shift_ms=0):
    t0 = pd.Timestamp("2026-08-01T06:00:00Z") + pd.Timedelta(milliseconds=shift_ms)
    return pd.DataFrame({
        "time": [t0, t0 + pd.Timedelta(seconds=1), t0 + pd.Timedelta(seconds=10)],
        "mission": "HydroGNSS", "sat_id": "HG1", "granule_id": "HG1_L2-SSM_20260801_H06", "product": "SSM",
        "product_version": "3.7", "track_id": [0, 0, 1], "sp_lat": [40.0, 40.1, 40.0],
        "sp_lon": [30.0, 30.0, 31.0], "ssm": pd.array([0.2, np.nan, 0.3], dtype="float32"),
        "q_any": pd.array([True, pd.NA, False], dtype="boolean"),
    })


def test_granule_key():
    assert granule_key("HG1_L1_20260801_H06") == granule_key("HG1_L2-SSM_20260801_H06") == "HG1_20260801_H06"
    assert granule_key("") == "" and granule_key(None) == ""


def test_exact_join():
    st: dict = {}
    out = join_l2(_l1(), _l2(), stats=st)
    assert st["matched"] == 6 and st["keys"] == ["sat_id", "granule", "track_id", "time"]
    assert len(out) == 12 and list(out.columns[:9]) == list(_l1().columns)
    assert out["ssm_ssm"].tolist()[:2] == pytest.approx([0.2, 0.2])          # both channels of epoch 0
    assert out["ssm_matched"].sum() == 6 and pd.isna(out["ssm_ssm"].iloc[4])  # epoch 2 not in L2
    assert str(out["ssm_q_any"].dtype) == "boolean" and out["ssm_dist_km"].max() == pytest.approx(0.0)


def test_tolerance_and_many():
    st: dict = {}
    join_l2(_l1(), _l2(shift_ms=300), stats=st)
    assert st["matched"] == 0
    out = join_l2(_l1(), _l2(shift_ms=300), tolerance="0.5s", stats=st)
    assert st["matched"] == 6 and out["ssm_ssm"].iloc[0] == pytest.approx(0.2)
    ft = _l2().assign(product="FT")
    both = join_products(_l1(), {"ssm": _l2(), "ft": ft})
    assert {"ssm_ssm", "ft_ssm", "ssm_matched", "ft_matched"} <= set(both.columns)


def test_duplicate_l2_keys():
    l2 = pd.concat([_l2().assign(channel=0), _l2().assign(channel=2)])
    with pytest.raises(ValueError):
        join_l2(_l1(), l2)
    out = join_l2(_l1(), l2, extra_keys=("channel",))
    assert out["ssm_matched"].sum() == 6


def test_cli_join(tmp_path):
    from pysgras.cli import main

    _l1().to_parquet(tmp_path / "l1.parquet")
    _l2().to_parquet(tmp_path / "ssm.parquet")
    assert main(["join", "--l1", str(tmp_path / "l1.parquet"), "--l2", f"soil={tmp_path / 'ssm.parquet'}",
                 "--out", str(tmp_path / "j.parquet"), "--signal", "L1"]) == 0
    j = pd.read_parquet(tmp_path / "j.parquet")
    assert len(j) == 6 and j["soil_matched"].sum() == 3 and "soil_ssm" in j
