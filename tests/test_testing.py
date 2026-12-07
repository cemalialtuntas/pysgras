"""The simulator and the reverse writers of pysgras.testing."""

import logging

import numpy as np
import pandas as pd
import pytest

from pysgras.filters import apply_l2, quality
from pysgras.missions.hydrognss import flags, read_ddms, read_l1, read_l2
from pysgras.missions.hydrognss.l1 import build_track_index
from pysgras.plot import ddm_arrays
from pysgras.schema import COLUMN_NAMES
from pysgras.testing import (
    SYNTHETIC_VERSION,
    random_surface,
    simulate_ddms,
    simulate_points,
    simulate_ssm,
    write_ddm_file,
    write_l1_file,
    write_l2_ssm_file,
)

BOX = (112.0, -44.0, 154.0, -10.0)
DAY = "2026-10-17"


@pytest.fixture(scope="module")
def day():
    return simulate_points(BOX, DAY, DAY, seed=3)


def test_points_are_a_complete_canonical_table(day):
    assert len(day) > 10_000 and list(day.columns[:len(COLUMN_NAMES)]) == list(COLUMN_NAMES)
    assert set(day["product_version"]) == {SYNTHETIC_VERSION} and set(day["mission"]) == {"HydroGNSS"}
    assert set(day["sat_id"]) == {"HG1", "HG2"} and set(day["channel"]) == {0, 1, 2, 3}
    assert day["time"].dt.strftime("%Y-%m-%d").eq(DAY).all()
    assert day["sp_lat"].between(BOX[1], BOX[3]).all() and day["sp_lon"].between(BOX[0], BOX[2]).all()
    assert day["inc_angle"].between(3, 62).all()
    for col in ("land_type", "coast_km", "antenna_gain_db", "coherent_fraction", "psr_peak_offset"):
        assert col in day and day[col].notna().all()
    hours = (day["time"] + pd.Timedelta(hours=3)).dt.floor("6h").dt.strftime("_%Y%m%d_H%H")
    assert (day["granule_id"].astype(str).str[6:] == hours).all()          # 6-hour granules


def test_same_arguments_same_table(day):
    again = simulate_points(BOX, DAY, DAY, seed=3)
    pd.testing.assert_frame_equal(day, again)
    other = simulate_points(BOX, DAY, DAY, seed=4)
    assert len(other) != len(day) or not np.allclose(other["reflectivity"][:100], day["reflectivity"][:100])


def test_surface_drives_the_values(day):
    l1 = day[(day["signal"] == "L1") & (day["pol"] == "LHCP")]
    water, land = l1[l1["land_type"] == 210], l1[l1["land_type"] != 210]
    sea, lakes = water[water["coherency"] == 0], water[water["coherency"] == 1]
    assert (sea["coast_km"] > 0).mean() > 0.9                               # positive over the sea
    assert len(sea) > 500 and len(land) > 500 and (land["coast_km"] <= 0).all()
    assert land["reflectivity"].std() > sea["reflectivity"].std()           # soil moisture varies
    if len(lakes) > 20:
        assert lakes["reflectivity"].mean() > sea["reflectivity"].mean() + 8   # smooth water
    wet, dry = land[land["land_type"] == 50], land[land["land_type"].isin([120, 200])]
    if len(wet) > 50 and len(dry) > 50:
        assert wet["reflectivity"].mean() > dry["reflectivity"].mean() + 3
    low = flags.any_set(l1["qflags"], ["low_snr"])
    assert (l1["snr"].to_numpy()[low] < 0.5).all() and (l1["snr"].to_numpy()[~low] >= 0.5).all()
    kept = quality.apply(l1)
    assert 0.3 * len(l1) < len(kept) < len(l1)


def test_options(day):
    one = simulate_points(BOX, DAY, DAY, seed=3, sats=(1,), channels=(0,), slots=2)
    assert set(one["sat_id"]) == {"HG1"} and set(one["pol"]) == {"LHCP"} and set(one["signal"]) == {"L1"}
    assert len(one) < len(day) / 8
    wide = simulate_points(BOX, DAY, DAY, seed=3, sats=(1,), channels=(0,), slots=2, clip=False)
    assert len(wide) > len(one) and not wide["sp_lat"].between(BOX[1], BOX[3]).all()
    all_sea = simulate_points(BOX, DAY, DAY, seed=3, sats=(1,), channels=(0,), slots=1,
                              surface=lambda lat, lon: np.zeros(np.shape(lat), dtype=int))
    assert set(all_sea["land_type"]) == {210} and (all_sea["coast_km"] > 0).all()
    surface = random_surface(5)
    kinds = surface(np.linspace(-60, 60, 400), np.linspace(-180, 180, 400))
    assert set(np.unique(kinds)) <= {0, 1, 2} and (kinds == 0).any() and (kinds == 1).any()


def test_file_written_from_points_reads_back(day, tmp_path, caplog):
    gid = day["granule_id"].value_counts().index[0]
    sat = gid[:3]
    wide = simulate_points(BOX, DAY, DAY, seed=3, clip=False)
    granule = wide[(wide["granule_id"] == gid) & (wide["sat_id"] == sat)]
    f = tmp_path / "metadata_L1_merged.nc"
    write_l1_file(f, granule)
    stats: dict = {}
    with caplog.at_level(logging.WARNING):
        back = read_l1(f, bbox=BOX, granule_id=gid, sat_id=sat, stats=stats)
    assert not caplog.records                                               # the version is a known one
    assert stats["varmap_missing"] == [] and stats["granule_attrs"]["LowSNRThreshold"] == 0.5
    want = granule[granule["sp_lat"].between(BOX[1], BOX[3]) & granule["sp_lon"].between(BOX[0], BOX[2])]
    keys = ["track_id", "channel", "time"]
    back, want = (t.sort_values(keys).reset_index(drop=True) for t in (back, want))
    assert len(back) == len(want) and set(back.columns) == set(want.columns)
    for col in want.columns:
        a, b = back[col], want[col]
        if a.dtype.kind == "f":
            np.testing.assert_allclose(a.to_numpy(), b.to_numpy(), rtol=1e-5, atol=1e-4, equal_nan=True,
                                       err_msg=col)
        elif col == "time":
            assert (a - b).abs().max() <= pd.Timedelta(milliseconds=1)
        else:
            assert (a.astype(str) == b.astype(str)).all(), col

    full = read_l1(f, granule_id=gid, sat_id=sat)                           # the tracks go beyond the box
    assert len(full) > len(back)
    entries, meta = build_track_index(f)
    assert len(entries) == granule["track_id"].nunique()
    screened = read_l1(f, bbox=BOX, granule_id=gid, sat_id=sat, prefilter=True, index=entries)
    assert len(screened) == len(back)

    broken = granule[~((granule["track_id"] == granule["track_id"].iloc[0]) & (granule["channel"] == 3)
                       & (granule["time"] == granule["time"].iloc[0]))]
    with pytest.raises(ValueError, match="front end"):
        write_l1_file(tmp_path / "broken.nc", broken)


def test_soil_moisture_table_and_file(day, tmp_path, caplog):
    ssm = simulate_ssm(day, seed=3)
    pd.testing.assert_frame_equal(ssm, simulate_ssm(day, seed=3))
    assert len(ssm) > 500 and ssm["granule_id"].str.contains("_L2-SSM_").all()
    filled = ssm.dropna(subset=["ssm"])
    assert 0.3 * len(ssm) < len(filled) < len(ssm)                          # some cells have no retrieval
    assert filled["ssm"].between(0.0, 0.6).all() and (ssm.loc[ssm["ssm"].isna(), "n_sp_lhcp"] == 0).all()
    assert (filled["land_cover"] != 210).all()
    assert np.corrcoef(filled["ssm"], filled["refl_lhcp_db"])[0, 1] > 0.9   # the model turned around
    assert simulate_ssm(day[day["land_type"] == 210]).empty

    gid = ssm["granule_id"].value_counts().index[0]
    one = ssm[ssm["granule_id"] == gid].sort_values(["track_id", "time"]).reset_index(drop=True)
    f = tmp_path / "L2OP-SSM.nc"
    write_l2_ssm_file(f, one)
    stats: dict = {}
    with caplog.at_level(logging.WARNING):
        back = read_l2(f, stats=stats).sort_values(["track_id", "time"]).reset_index(drop=True)
    assert not caplog.records and stats["varmap_missing"] == []
    assert stats["product_version"] == SYNTHETIC_VERSION
    assert set(back["granule_id"]) == {gid} and set(back["sat_id"]) == {gid[:3]} and len(back) == len(one)
    assert (back["time"] - one["time"]).abs().max() <= pd.Timedelta(milliseconds=1)
    empty = one["ssm"].isna().to_numpy()
    numbers = ("ssm", "refl_lhcp_db", "uncertainty_db", "sp_lat", "sp_lon", "n_sp_lhcp", "n_sp_l5",
               "land_cover")
    for col in numbers:
        np.testing.assert_allclose(back[col].to_numpy(dtype="float64", na_value=np.nan),
                                   one[col].to_numpy(dtype="float64"), rtol=1e-5, atol=1e-5, equal_nan=True)
    for col in ("q_any", "q_snr_l1_lhcp", "aux_no_dynamic", "alg_single_pol", "l1_low_quality"):
        assert back[col].isna().to_numpy().tolist() == empty.tolist()       # no retrieval: no flags
        assert (back[col][~empty].astype(bool).to_numpy() == one[col][~empty].to_numpy()).all()
    kept = apply_l2(read_l2(f, drop_empty=True))
    assert 0 < len(kept) < (~empty).sum() + 1


def test_maps_follow_the_surface_and_the_snr(day, tmp_path):
    wide = simulate_points(BOX, DAY, DAY, seed=3, clip=False)
    gid = wide["granule_id"].value_counts().index[0]
    granule = wide[wide["granule_id"] == gid]
    first = granule[granule["channel"] == 0]
    tid = int(first.groupby("track_id").size().idxmax())
    track = first[first["track_id"] == tid].sort_values("time").reset_index(drop=True)
    ddm, scaling = simulate_ddms(track, seed=3)
    assert ddm.shape == (len(track), 52, 20) and ddm.dtype == np.uint16 and ddm.max() > 60000
    write_ddm_file(tmp_path / "DDMs.nc", track, ddm)
    write_l1_file(tmp_path / "metadata_L1_merged.nc", granule, ddm_scaling={(tid, 0): scaling})

    raw = read_ddms(str(tmp_path / "DDMs.nc"), tid, 0)
    assert not raw.scaled and len(raw.time) == len(track)
    maps = read_ddms(str(tmp_path / "DDMs.nc"), tid, 0, metadata=str(tmp_path / "metadata_L1_merged.nc"))
    assert maps.scaled and np.allclose(maps.sp_row(), 25.0)
    peak = maps.power_db().max(axis=(1, 2))
    want = 10.0 * np.log10(1.0 + 10.0 ** (track["snr"].to_numpy(dtype="float64") / 10.0))
    assert np.abs(peak - want).max() < 1.0                                  # the peak stands by the SNR
    one = read_ddms(str(tmp_path / "DDMs.nc"), tid, 0, [track["time"].iloc[5]])
    assert len(one.time) == 1
    arrays = ddm_arrays(maps, 0)
    assert arrays["pn_db"].shape == (52, 20) and abs(arrays["delay_us"][25]) < 1e-6

    def width(kind_row):                                                    # pixels above half the peak
        m, s = simulate_ddms(kind_row, seed=1)
        p = m[0].astype(float) * s[0]
        floor = np.median(p[:15])
        return int(((p - floor) > 0.5 * (p.max() - floor)).sum())

    row = track.iloc[[0]].assign(snr=12.0)
    sea = width(row.assign(land_type=210, coherency=0))
    land = width(row.assign(land_type=130, coherency=0))
    lake = width(row.assign(land_type=210, coherency=1))
    assert sea > land > lake
