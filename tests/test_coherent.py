"""Coherent-channel (L1B-CC) reader on a synthetic file with the real group structure."""

import numpy as np
import pytest

from pysgras.missions.hydrognss.coherent import read_coherent
from pysgras.missions.hydrognss.l1 import build_track_index, read_l1_metadata
from pysgras.testing import add_coherent as _add_coherent
from tests.test_l1_reader import _make

BOX = (25.5, 35.7, 45.0, 42.2)


@pytest.fixture
def cc_file(tmp_path):
    f = tmp_path / "metadata_L1_merged.nc"
    _make(f)
    return f


def test_confined_version_screens_tracks(cc_file):
    _add_coherent(cc_file, "2.1.8.7")
    st: dict = {}
    df = read_coherent(cc_file, bbox=BOX, granule_id="g", sat_id="HG1", stats=st)
    assert st["screening"] == "track" and st["coherent_missing"] == []
    assert set(df["track_id"]) == {0} and len(df) == 2 * 125          # track 1 screened out at 1 Hz
    assert df["signal"].dtype == "category" and set(df["pol"]) == {"LHCP", "RHCP"}
    assert df["coherence_coef"].dtype == np.float32
    assert (df["coherent_flag"] == (df["coherence_coef"] >= 0.6)).all()
    c0 = df[df["channel"] == 0]
    assert c0["low_quality"].sum() == 25 and (c0["selected_lag"] == 1).all()
    assert df[df["channel"] == 1]["low_quality"].isna().all()        # extras only where present
    assert st["optional_present"] == ["low_quality", "selected_lag"]
    assert df.attrs["coherent_attrs"]["CoherentIntegrationTime"] == 4.0
    assert df["time"].is_monotonic_increasing
    entries, _ = build_track_index(cc_file)
    st2: dict = {}
    df2 = read_coherent(cc_file, bbox=BOX, index=entries, stats=st2)
    assert len(df2) == len(df) and st2["tracks_skipped_index"] == 1


def test_unconfined_version_reads_samples(cc_file):
    _add_coherent(cc_file, "2.1.7.2")
    entries, _ = build_track_index(cc_file)
    st: dict = {}
    df = read_coherent(cc_file, bbox=BOX, index=entries, stats=st)
    assert st["screening"] == "samples" and st["tracks_skipped_index"] == 0
    assert set(df["track_id"]) == {0, 1} and len(df) == 4 * 125      # 25 Hz positions decide
    one = read_coherent(cc_file, bbox=BOX, channels=(1,))
    assert set(one["channel"]) == {1} and len(one) == 2 * 125
    assert read_coherent(cc_file, bbox=(0, 0, 1, 1)).empty


def test_one_hz_reader_reads_coherent_fraction(cc_file):
    _add_coherent(cc_file)
    df = read_l1_metadata(cc_file, bbox=BOX, prefilter=False)
    sel = df["track_id"] == 0
    assert np.allclose(df.loc[sel, "coherent_fraction"], 0.2)
    assert df.loc[~sel, "coherent_fraction"].isna().all()
