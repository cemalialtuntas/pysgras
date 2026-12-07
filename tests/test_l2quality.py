"""L2 quality presets and the SSM cell reduction (synthetic tables)."""

import numpy as np
import pandas as pd
import pytest

from pysgras.filters.l2quality import apply_l2, infer_table, presets, report_l2, ssm_cells


def _ssm(v37=True):
    n = 6
    df = pd.DataFrame({
        "granule_id": "HG1_L2-SSM_20261001_H00", "track_id": [0, 0, 0, 0, 1, 1],
        "sp_lat": [40.0, 40.01, 40.02, 41.0, 10.0, 10.01], "sp_lon": [30.0, 30.01, 30.02, 30.0, 20.0, 20.0],
        "ssm": pd.array([0.2, 0.2, 0.2, np.nan, 0.3, 0.3], dtype="float32"),
        "n_sp_lhcp": pd.array([3, 3, 3, 0, 1, 1], dtype="Int16"),
        "ssm_quality": pd.array([4096] * n, dtype="UInt32"),
    })
    for b in ("q_std_l1_lhcp", "q_std_l1_rhcp", "q_std_l5_lhcp", "q_snr_l1_lhcp", "q_snr_l1_rhcp",
              "q_snr_l5_lhcp", "q_high_elevation", "q_high_slope", "q_peak_distance", "q_clip_min",
              "q_clip_max", "q_high_coherence"):
        df[b] = pd.array([False] * n, dtype="boolean")
    df.loc[4, "q_clip_max"] = True
    df["aux_no_dynamic"] = pd.array([False, False, True, False, False, False], dtype="boolean")
    if v37:
        df["l1_low_quality"] = pd.array([False, False, False, pd.NA, False, True], dtype="boolean")
    return df


def test_infer_and_presets():
    assert infer_table(_ssm()) == "l2_ssm"
    assert infer_table(pd.DataFrame(columns=["water_flag", "psr_peak_offset"])) == "l2_si_low"
    assert infer_table(pd.DataFrame(columns=["water_flag"])) == "l2_si_high"
    assert presets("l2_sws") == ["wind", "sea_ice"]
    with pytest.raises(ValueError):
        infer_table(pd.DataFrame(columns=["x"]))


def test_ssm_default_strict_and_report():
    df = _ssm()
    assert len(apply_l2(df, "lenient")) == 3          # NaN ssm, clipped row, l1_low_quality row out
    assert len(apply_l2(df)) == 2                     # and the row without dynamic auxiliary data
    assert len(apply_l2(df, "strict")) == 2           # rows 0-1 have 3 points
    rep = report_l2(df)
    assert rep.set_index("criterion").loc["total", "n_rejected"] == 4
    with pytest.warns(UserWarning):
        assert len(apply_l2(_ssm(v37=False))) == 3    # 3.6: no l1_low_quality column, skipped


def test_ssm_cells():
    c = ssm_cells(_ssm())
    assert len(c) == 3 and c["n_rows"].tolist() == [3, 1, 2]   # 3 + 1 points on track 0, 2 on track 1
    assert {"ease_row", "ease_col", "cell_lat", "cell_lon"} <= set(c.columns)


def test_si_fb_sws():
    si = pd.DataFrame({"water_flag": pd.array([True, False, pd.NA], dtype="boolean"),
                       "si_bad": pd.array([False, True, False], dtype="boolean"),
                       "psr_peak_offset": pd.array([1, 0, 5], dtype="Int16")})
    assert len(apply_l2(si)) == 1
    fb = pd.DataFrame({"agb": [100.0, np.nan], "quality": ["valid", "non_forest"],
                       "agb_valid": pd.array([True, False], dtype="boolean")})
    assert len(apply_l2(fb)) == 1
    sws = pd.DataFrame({"u10": [5.0, np.nan, np.nan],
                        "sea_ice": pd.array([False, True, True], dtype="boolean"),
                        "qc_pass": pd.array([True, False, pd.NA], dtype="boolean")})
    assert len(apply_l2(sws)) == 1 and len(apply_l2(sws, "sea_ice")) == 1
    with pytest.raises(ValueError):
        apply_l2(sws, "strict")
    with pytest.warns(UserWarning, match="every row rejected"):
        assert len(apply_l2(si.drop(columns="si_bad"))) == 0     # required flag absent
