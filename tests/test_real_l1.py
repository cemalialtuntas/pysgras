"""Real-data checks on local HydroGNSS ``metadata_L1_merged.nc`` files (skipped when absent).

HydroGNSS data cannot be stored in the repository (ESA data policy), so CI runs only the synthetic
tests. Locally, download one granule once, e.g.

    pysgras get --date 2026-08-01 --hour 6 --sat 1 --out data/raw

Every ``data/raw/*/metadata_L1_merged.nc`` is tested (one per processor version is useful), or set
``PYSGRAS_L1_FILES`` to a list of files separated by the path separator.

Two kinds of checks:
- reader: PySGRAS values equal values read directly with h5py (independent code path);
- product: documented or observed product behaviour (thresholds, flag composition). A failure
  there means the processor changed; update docs/reference/hydrognss and the varmap.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

h5py = pytest.importorskip("h5py")

from pysgras.missions.hydrognss.flags import BIT  # noqa: E402
from pysgras.missions.hydrognss.l1 import build_track_index, read_l1_metadata  # noqa: E402

RAW = Path(__file__).resolve().parents[1] / "data/raw"
if os.environ.get("PYSGRAS_L1_FILES"):
    FILES = [Path(p) for p in os.environ["PYSGRAS_L1_FILES"].split(os.pathsep) if p]
else:
    FILES = sorted(RAW.glob("*/metadata_L1_merged.nc"))

pytestmark = [
    pytest.mark.realdata,
    pytest.mark.skipif(not FILES, reason=f"no local L1 merged file in {RAW}"),
]

DATENUM_1970 = 719529.0


def _bit(q, name):
    return ((np.asarray(q, dtype=np.uint64) >> np.uint64(BIT[name])) & np.uint64(1)).astype(bool)


@pytest.fixture(scope="module", params=FILES or [None], ids=lambda p: p.parent.name if p else "none")
def l1_file(request):
    return request.param


@pytest.fixture(scope="module")
def table(l1_file):
    st: dict = {}
    df = read_l1_metadata(l1_file, granule_id="real", sat_id="HG1", stats=st)
    return df, st


@pytest.fixture(scope="module")
def h5(l1_file):
    with h5py.File(l1_file, "r") as f:
        yield f


def test_granule_attrs(table):
    df, st = table
    assert len(df) > 1000
    assert st["varmap_missing"] == [], st["varmap_missing"]   # varmap matches the file version
    ga = st["granule_attrs"]
    assert ga["pysgras_varmap"] == "l1_merged_v1.yaml"
    for k in ("L1Merge_ProcessorVersion", "L1b_ProcessorVersion", "LowSNRThreshold",
              "VeryLowSNRThreshold", "LowAGSPThreshold"):
        assert k in ga, k


def test_values_match_h5py(table, h5):
    df, _ = table
    rng = np.random.default_rng(1)
    rows = df.iloc[rng.choice(len(df), size=min(200, len(df)), replace=False)]
    for _, r in rows.iterrows():
        tg = h5[f"{int(r.track_id):06d}"]
        ig = tg[f"Channel{int(r.channel)}/Incoherent"]
        dn = np.asarray(tg["IntegrationMidPointTime"][()], dtype="float64")
        t = pd.to_datetime(np.round((dn - DATENUM_1970) * 86400.0, 3), unit="s", utc=True)
        k = int(np.argmin(np.abs(t.asi8 - r.time.value)))
        assert abs(t.asi8[k] - r.time.value) < 1e6  # 1 ms
        assert r.sp_lat == pytest.approx(float(tg["SpecularPointLat"][k]), abs=1e-6)
        lon = ((float(tg["SpecularPointLon"][k]) + 180.0) % 360.0) - 180.0
        assert r.sp_lon == pytest.approx(lon, abs=1e-5)
        for col, var in (("snr", "DDMSNRAtPeakSingleDDM"), ("reflectivity", "ReflectionCoefficientAtSP")):
            v = float(ig[var][k])
            assert (np.isnan(v) and np.isnan(r[col])) or r[col] == pytest.approx(v, rel=1e-5, abs=1e-5)
        q = np.array([r.qflags], dtype=np.uint64)
        assert _bit(q, "low_quality")[0] == bool(ig["LowOverallQuality"][k])
        assert _bit(q, "very_low_snr")[0] == bool(ig["VeryLowSNR"][k])
        assert _bit(q, "rfi")[0] == bool(ig["RFInterferenceFlag"][k])
        assert _bit(q, "psr_bad")[0] == (int(ig["PSRQualityFlags"][k]) == 1)
        assert _bit(q, "px_qc_fail")[0] == (int(ig["QC_pass_flag"][k]) == 0)
        sig = str(tg[f"Channel{int(r.channel)}"].attrs["SignalFrequency"]).upper()
        assert r.signal == ("L5" if ("L5" in sig or "E5" in sig) else "L1")


def test_product_thresholds_match_flags(table):
    df, st = table
    ga = st["granule_attrs"]
    snr = df["snr"].to_numpy()
    ok = np.isfinite(snr)
    for flag, thr in (("low_snr", ga["LowSNRThreshold"]), ("very_low_snr", ga["VeryLowSNRThreshold"])):
        mism = (_bit(df.qflags, flag)[ok] != (snr[ok] < thr)).mean()
        assert mism < 1e-3, f"{flag} vs SNR < {thr}: {mism:.4f} mismatch"
    if "antenna_gain_db" in df:
        g = df["antenna_gain_db"].to_numpy()
        okg = np.isfinite(g)
        mism = (_bit(df.qflags, "low_agsp")[okg] != (g[okg] < ga["LowAGSPThreshold"])).mean()
        assert mism < 1e-3, f"low_agsp vs gain: {mism:.4f} mismatch"


def test_product_low_overall_quality_composition(table):
    """Observed in L1b 1.4.4.0: LowOverallQuality == VeryLowSNR OR RFInterferenceFlag."""
    df, _ = table
    q = df["qflags"].to_numpy()
    lhs = _bit(q, "low_quality")
    rhs = _bit(q, "very_low_snr") | _bit(q, "rfi")
    assert (lhs != rhs).sum() == 0, "LowOverallQuality composition changed; update flags notes"


def test_index_gives_same_points(table, l1_file):
    """A complete track index must not change the result of an AOI read, only skip tracks."""
    df, _ = table
    lat0, lon0 = float(df.sp_lat.median()), float(df.sp_lon.median())
    bbox = (lon0 - 8, lat0 - 5, lon0 + 8, lat0 + 5)
    ref = read_l1_metadata(l1_file, bbox=bbox, prefilter=False)
    entries, meta = build_track_index(l1_file)
    assert meta["complete"] and len(entries) >= df.track_id.nunique()
    st: dict = {}
    got = read_l1_metadata(l1_file, bbox=bbox, prefilter=False, stats=st, index=entries)
    key = ["track_id", "channel", "time"]
    pd.testing.assert_frame_equal(ref.sort_values(key).reset_index(drop=True),
                                  got.sort_values(key).reset_index(drop=True))
    assert st["tracks_skipped_index"] > 0



def test_index_never_misses_a_track(h5, l1_file):
    """Random boxes: every track with a point in the box must be an index candidate."""
    from pysgras.access.trackindex import may_hit

    entries, _ = build_track_index(l1_file)
    pts = {}
    for g in entries:
        la = np.asarray(h5[g]["SpecularPointLat"][()], dtype="float64")
        lo = ((np.asarray(h5[g]["SpecularPointLon"][()], dtype="float64") + 180.0) % 360.0) - 180.0
        pts[g] = (la, lo)
    rng = np.random.default_rng(0)
    hits = cand = 0
    for _ in range(300):
        lat0, lon0 = rng.uniform(-80, 75), rng.uniform(-180, 180)
        lon1 = lon0 + rng.uniform(0.5, 15)
        lon1 = lon1 - 360.0 if lon1 >= 180.0 else lon1
        box = (lon0, lat0, lon1, lat0 + rng.uniform(0.5, 10))
        for g, (la, lo) in pts.items():
            inlat = (la >= box[1]) & (la <= box[3])
            inlon = (lo >= box[0]) & (lo <= box[2]) if box[0] <= box[2] else (lo >= box[0]) | (lo <= box[2])
            hit = bool((inlat & inlon).any())
            mh = may_hit(entries[g], box)
            assert mh or not hit, f"track {g} crosses {box} but the index rules it out"
            hits += hit
            cand += mh
    assert cand < 1.5 * hits                                   # few false candidates


# ------------------------------------------------------------ coherent (L1B-CC) --
def _cc_samples(h5):
    """All 25 Hz positions per (track, channel), read directly with h5py."""
    out = {}
    for g in [k for k in h5 if k.isdigit()]:
        for c in [k for k in h5[g] if k.startswith("Channel")]:
            cc = h5[g][c].get("Coherent")
            if cc is None or "Time_CoherentInt" not in cc or cc["Time_CoherentInt"].shape[0] == 0:
                continue
            la = np.asarray(cc["Latitudes_CoherentInt"][()], dtype="float64")
            lo = ((np.asarray(cc["Longitudes_CoherentInt"][()], dtype="float64") + 180.0) % 360.0) - 180.0
            out[(int(g), int(c[7:]))] = (la, lo)
    return out


def test_coherent_values_and_completeness(h5, l1_file):
    """25 Hz reader: values equal h5py; every sample in a box is found, with and without index."""
    from pysgras.missions.hydrognss.coherent import read_coherent

    pts = _cc_samples(h5)
    assert pts
    allp = np.concatenate([np.c_[la, lo] for la, lo in pts.values()])
    allp = allp[np.isfinite(allp).all(axis=1)]
    rng = np.random.default_rng(2)
    entries, _ = build_track_index(l1_file)
    for lat0, lon0 in allp[rng.choice(len(allp), size=4, replace=False)]:
        box = (lon0 - 3, lat0 - 2, lon0 + 3, lat0 + 2)
        ref = sum(int(((la >= box[1]) & (la <= box[3]) & (lo >= box[0]) & (lo <= box[2])).sum())
                  for la, lo in pts.values())
        st: dict = {}
        df = read_coherent(l1_file, bbox=box, stats=st)
        assert len(df) == ref > 0
        assert len(read_coherent(l1_file, bbox=box, index=entries)) == ref
        assert st["coherent_missing"] == []
    for _, r in df.iloc[rng.choice(len(df), size=min(100, len(df)), replace=False)].iterrows():
        cc = h5[f"{int(r.track_id):06d}/Channel{int(r.channel)}/Coherent"]
        dn = np.asarray(cc["Time_CoherentInt"][()], dtype="float64")
        t = pd.to_datetime(np.round((dn - DATENUM_1970) * 86400.0, 3), unit="s", utc=True)
        k = int(np.argmin(np.abs(t.asi8 - r.time.value)))
        assert abs(t.asi8[k] - r.time.value) < 1e6
        assert r.sp_lat == pytest.approx(float(cc["Latitudes_CoherentInt"][k]), abs=1e-6)
        v = float(cc["CoherenceCoefficient"][k])
        assert (np.isnan(v) and np.isnan(r.coherence_coef)) or r.coherence_coef == pytest.approx(v, abs=1e-6)
        assert int(r.coherent_flag) == int(cc["WF_CoherenceFlag"][k])


def test_product_coherent_flag_threshold(h5):
    """PM5 A.5.3: WF_CoherenceFlag is 1 where CoherenceCoefficient >= 0.6."""
    n = bad = 0
    for g in [k for k in h5 if k.isdigit()]:
        for c in [k for k in h5[g] if k.startswith("Channel")]:
            cc = h5[g][c].get("Coherent")
            if cc is None or "CoherenceCoefficient" not in cc:
                continue
            coef, flag = cc["CoherenceCoefficient"][()], cc["WF_CoherenceFlag"][()]
            ok = np.isfinite(coef)
            n += int(ok.sum())
            bad += int(((coef[ok] >= 0.6) != (flag[ok] == 1)).sum())
    assert n > 0 and bad == 0, f"{bad} of {n} samples disagree with CC >= 0.6"
