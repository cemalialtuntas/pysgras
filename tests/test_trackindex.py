import numpy as np
import pandas as pd
import pytest

from pysgras.access import trackindex as ti
from pysgras.access.catalog import Granule
from pysgras.missions.hydrognss.l1 import build_track_index, read_l1_metadata
from tests.test_l1_reader import _make


def test_lon_interval_and_overlap():
    assert ti.lon_interval([10, 12, 11]) == (10.0, 12.0)
    lo, hi = ti.lon_interval([179.5, -179.5, 179.9])          # crosses the antimeridian
    assert lo == 179.5 and hi == -179.5
    assert np.isnan(ti.lon_interval([np.nan])[0])
    assert ti.lon_overlap(179.5, -179.5, 170, 180) and ti.lon_overlap(179.5, -179.5, -180, -179)
    assert not ti.lon_overlap(10, 12, 20, 30)
    assert ti.lon_overlap(10, 12, 160, 20)                     # wrapping bbox


def test_may_hit():
    e = {"n": 5, "n_valid": 5, "lat_min": 38.0, "lat_max": 38.1, "lon_lo": 30.0, "lon_hi": 30.1}
    assert ti.may_hit(e, (25, 35, 45, 42))
    assert not ti.may_hit(e, (25, 40, 45, 42))                 # latitude band misses
    assert not ti.may_hit(e, (0, 35, 10, 42))                  # longitude misses
    assert ti.may_hit({"lat_min": 38.0, "lat_max": 38.1}, (0, 35, 10, 42))  # lon unknown: keep
    assert ti.may_hit({"n": 5, "n_valid": 0}, None)                 # no bbox: always read
    assert not ti.may_hit({"n": 5, "n_valid": 0}, (0, 0, 1, 1))


def test_track_path_is_tight_for_long_tracks():
    # long diagonal track from (0, 0) to (40, 40): its ranges cover the box (30..40 lon, 0..10 lat),
    # but the track itself never comes near it
    lat = np.linspace(0, 40, 401)
    lon = np.linspace(0, 40, 401)
    e = {"n": 401, "n_valid": 401, "lat_min": 0.0, "lat_max": 40.0, "lon_lo": 0.0, "lon_hi": 40.0}
    box = (30.0, 0.0, 40.0, 10.0)
    assert ti.may_hit(e, box)                                  # ranges alone: candidate
    e.update(ti.track_path(lat, lon))
    assert len(e["path_lat"]) == 41 and e["path_dlat"] == pytest.approx(1.0)
    assert not ti.may_hit(e, box)                              # path: certainly outside
    assert ti.may_hit(e, (19.5, 19.5, 20.5, 20.5))             # box on the track
    assert ti.may_hit(e, (20.3, 20.1, 20.4, 20.2))             # small box between two vertices
    assert ti.may_hit(e, (-180, -90, 180, 90))                 # global box
    # antimeridian
    p = ti.track_path(np.linspace(10, 12, 50), np.linspace(179, 181, 50) - 0.0)
    e2 = {"lat_min": 10.0, "lat_max": 12.0, **p}
    assert ti.may_hit(e2, (-180, 10, -179.5, 12)) and not ti.may_hit(e2, (0, 10, 10, 12))


def test_reader_fills_and_uses_index(tmp_path):
    f = tmp_path / "m.nc"
    _make(f)
    bbox = (25.5, 35.7, 45.0, 42.2)
    idx: dict = {}
    st1: dict = {}
    df1 = read_l1_metadata(f, bbox=bbox, prefilter=False, stats=st1, index=idx)
    assert set(idx) == {"000000", "000001", "000002"}
    assert "lon_lo" not in idx["000001"]                       # far track: latitude only
    assert "t_start" in idx["000000"] and idx["000000"]["prn"] == 7
    st2: dict = {}
    df2 = read_l1_metadata(f, bbox=bbox, prefilter=False, stats=st2, index=idx)
    assert st2["tracks_skipped_index"] == 1 and len(df2) == len(df1) == 20
    st3: dict = {}
    df3 = read_l1_metadata(f, bbox=(0, 35, 10, 42), prefilter=False, stats=st3, index=idx)
    assert len(df3) == 0 and st3["tracks_skipped_index"] == 3


def test_build_save_load_query(tmp_path):
    f = tmp_path / "m.nc"
    _make(f)
    entries, meta = build_track_index(f)
    assert meta["complete"] and len(entries) == 3
    assert all("lon_lo" in e and "t_start" in e for e in entries.values())
    g = Granule(pd.Timestamp("2026-08-01").date(), 0, 1)
    p = ti.save(ti.index_path(tmp_path / "idx", g), entries, {**meta, "granule_id": g.id, "file_size": 123})
    back, m = ti.load(p, file_size=123)
    assert m["complete"] and back["000000"]["lat_min"] == entries["000000"]["lat_min"]
    assert ti.is_complete(back, m) and m["format"] == ti.FORMAT
    assert isinstance(back["000000"]["prn"], int) and back["000000"]["path_lat"].dtype == np.float32
    np.testing.assert_allclose(back["000000"]["path_lat"], entries["000000"]["path_lat"])
    assert ti.load(p, file_size=999) is None                   # reprocessed file: stale
    q = ti.query(tmp_path / "idx", (25.5, 35.7, 45.0, 42.2), "2026-08-01", "2026-08-02")
    assert sorted(q["group"]) == ["000000", "000002"] and (q["granule_id"] == g.id).all()
    assert ti.query(tmp_path / "idx", (25.5, 35.7, 45.0, 42.2), "2026-08-02", "2026-08-03").empty


def test_latest_day_summary_and_update_range(tmp_path):
    from pysgras.pipeline.runner import update_ranges

    idx = tmp_path / "idx"
    meta = {"complete": True, "L1Merge_ProcessorVersion": "1.4.4.1"}
    ent = {"000000": {"n": 3, "n_valid": 3, "lat_min": 1.0, "lat_max": 2.0}}
    for sat, day, hour in ((1, "2026-08-01", 0), (1, "2026-08-03", 18), (2, "2026-08-02", 6)):
        g = Granule(pd.Timestamp(day).date(), hour, sat)
        ti.save(ti.index_path(idx, g), ent, {**meta, "granule_id": g.id})
    assert str(ti.latest_day(idx, "HG1")) == "2026-08-03" and ti.latest_day(idx, "HG3") is None
    sm = ti.summary(idx)
    assert sm.granules.sum() == 3 and set(sm.sat) == {"HG1", "HG2"} and (sm.versions == "1.4.4.1").all()
    r = update_ranges(idx, (1, 2), today="2026-08-20", recheck_days=7)
    assert r == {1: ("2026-07-27", "2026-08-20"), 2: ("2026-07-26", "2026-08-20")}
    with pytest.raises(ValueError):
        update_ranges(tmp_path / "empty", (1,), today="2026-08-20")
