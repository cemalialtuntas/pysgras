"""Reader tests on a synthetic file that mimics the real metadata_L1_merged structure."""

import netCDF4
import numpy as np
import pandas as pd

from pysgras.missions.hydrognss.flags import BIT
from pysgras.missions.hydrognss.l1 import load_varmap, read_l1_metadata, to_time
from pysgras.testing import DATENUM_2026_08_01 as DN_2026_08_01
from pysgras.testing import make_l1_file as _make


def _vm_prefilter_on():
    import copy

    vm = copy.deepcopy(load_varmap())
    vm["prefilter"]["enabled"] = True
    return vm


def test_reader_real_structure(tmp_path):
    f = tmp_path / "metadata_L1_merged.nc"
    _make(f)
    st = {}
    df = read_l1_metadata(f, varmap=_vm_prefilter_on(), bbox=(25.5, 35.7, 45.0, 42.2),
                          granule_id="g", sat_id="HG1", stats=st)
    # prefilter keeps only track 0 (track 2 is never listed active, track 1 is far away)
    assert st["tracks_total"] == 3 and st["tracks_candidate"] == 1 and st["tracks_used"] == 1
    assert len(df) == 10  # 5 epochs x 2 channels
    assert set(df["signal"]) == {"L1", "L5"} and set(df["pol"]) == {"LHCP", "RHCP"}
    assert set(df["gnss_system"]) == {"Galileo"}
    assert df["product_version"].iloc[0] == "1.4.4.1"
    assert df["time"].min() == pd.Timestamp("2026-08-01T01:00:00Z")
    assert {"reflectivity_px", "coast_km", "svn", "channel_id"} <= set(df.columns)
    q = df["qflags"].to_numpy()
    assert int(((q >> np.uint64(BIT["rfi"])) & np.uint64(1)).sum()) == 2
    assert int(((q >> np.uint64(BIT["px_qc_fail"])) & np.uint64(1)).sum()) == 2
    assert int(((q >> np.uint64(BIT["gain_estimate"])) & np.uint64(1)).sum()) == 2
    assert df["psr_peak_offset"].tolist()[:5] == [0, 2, 4, 14, 1]
    vm_missing = set(st["varmap_missing"])
    assert "track_vars.land_type" in vm_missing and "channel_vars.ant_temp_nadir" in vm_missing
    assert not {"channel_vars.reflectivity", "track_vars.inc_angle", "flags.rfi"} & vm_missing
    ga = st["granule_attrs"]
    assert ga["L1b_ProcessorVersion"] == "1.4.4.0" and ga["LowSNRThreshold"] == 0.5
    assert "HighIncidenceAngleThreshold" not in ga and df.attrs["granule_attrs"] == ga


def test_reader_without_prefilter_reads_all_matching_tracks(tmp_path):
    f = tmp_path / "m.nc"
    _make(f)
    st = {}
    df = read_l1_metadata(f, varmap=_vm_prefilter_on(), bbox=(25.5, 35.7, 45.0, 42.2),
                          prefilter=False, stats=st)
    assert st["tracks_candidate"] == 3 and st["tracks_used"] == 2
    assert len(df) == 20


def test_varmap_registry(tmp_path, caplog):
    from pysgras.missions.hydrognss.l1 import select_varmap

    assert select_varmap("1.4.3.2") == ("l1_merged_v1.yaml", True)
    assert select_varmap("1.4.4.1") == ("l1_merged_v1.yaml", True)
    assert select_varmap("2.0.0") == ("l1_merged_v1.yaml", False)
    f = tmp_path / "m.nc"
    _make(f)
    st: dict = {}
    read_l1_metadata(f, bbox=(25.5, 35.7, 45.0, 42.2), prefilter=False, stats=st)
    assert st["granule_attrs"]["pysgras_varmap"] == "l1_merged_v1.yaml"
    with netCDF4.Dataset(f, "a") as nc:
        nc.setncattr("L1Merge_ProcessorVersion", "9.9.9")
    with caplog.at_level("WARNING"):
        read_l1_metadata(f, bbox=(25.5, 35.7, 45.0, 42.2), prefilter=False)
    assert "unknown processor version" in caplog.text


def test_signal_labels_case_insensitive():
    from pysgras.missions.hydrognss.l1 import _label

    table = load_varmap()["labels"]["signal"]
    assert [_label(s, table) for s in ("GPS_L1", "GALILEO_E1", "Galileo_E5", "gps_l5")] == [
        "L1", "L1", "L5", "L5"]


def test_flag_bit_order_is_stable():
    from pysgras.missions.hydrognss.flags import FLAG_BITS

    assert FLAG_BITS[:12] == ("low_quality", "low_snr", "very_low_snr", "direct_signal_in_ddm",
                              "high_noise_kurtosis", "low_agsp", "rfi", "px_rfi",
                              "px_correlator_anomaly", "px_sea_ice", "px_qc_fail", "psr_bad")
    assert FLAG_BITS[12] == "gain_estimate"


def test_datenum():
    t = to_time(np.array([DN_2026_08_01 + 0.5]), "datenum")
    assert t[0] == pd.Timestamp("2026-08-01T12:00:00Z")


def test_packaged_varmap_complete():
    vm = load_varmap()
    assert vm["time"]["units"] == "datenum"
    assert vm["track_vars"]["sp_lat"] == "SpecularPointLat"
