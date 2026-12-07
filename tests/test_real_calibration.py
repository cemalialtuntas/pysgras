"""Real-data checks of the L1a calibration readers (skipped without local files).

Download the files of a granule once, e.g.
    pysgras get --date 2026-08-01 --hour 6 --sat 1 --kind direct_l1 --out data/raw
(and direct_l5, bb_nadir_l1_lhcp ... bb_zenith_l5). Every data/raw/<granule> folder with a
direct-signal or blackbody file is tested.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

h5py = pytest.importorskip("h5py")

from pysgras.missions.hydrognss import calibration as cal  # noqa: E402

RAW = Path(__file__).resolve().parents[1] / "data/raw"
DIRS = sorted({p.parent for p in RAW.glob("*/directSignalPower*.nc")}
              | {p.parent for p in RAW.glob("*/blackbody*.nc")})
DATENUM_1970 = 719529.0

pytestmark = [pytest.mark.realdata,
              pytest.mark.skipif(not DIRS, reason=f"no calibration files in {RAW}")]


@pytest.fixture(scope="module", params=DIRS or [None], ids=lambda p: p.name if p else "none")
def gdir(request):
    return request.param


def _t(dn):
    sec = np.round((np.asarray(dn, "float64") - DATENUM_1970) * 86400.0, 3)
    return pd.to_datetime(sec, unit="s", utc=True)


def test_direct_signal_values(gdir):
    for p in sorted(gdir.glob("directSignalPower*.nc")):
        st: dict = {}
        df = cal.read_direct_signal(p, stats=st)
        assert st["missing"] == [], st["missing"]
        with h5py.File(p, "r") as f:
            assert len(df) == f["DateTime"].shape[0] > 10000
            assert (df["time"].to_numpy() == _t(f["DateTime"][()]).to_numpy()).all()
            for col, var in (("signal_power", "SignalPower"), ("sys_gain_db", "SystemGainCorrected"),
                             ("ant_temp_k", "AntennaTemperature"),
                             ("eirp_measured_dbw", "EIRPtoReceiverMeasured")):
                np.testing.assert_allclose(df[col].to_numpy(), f[var][()], equal_nan=True)
        assert df["rx_temp_k"].between(20, 400).mean() > 0.99     # K, although the attribute says dB
        assert not df.duplicated(["time", "svn"]).any()


def test_direct_gnss_system_matches_metadata(gdir):
    meta = gdir / "metadata_L1_merged.nc"
    files = sorted(gdir.glob("directSignalPower*.nc"))
    if not meta.exists() or not files:
        pytest.skip("needs metadata_L1_merged.nc and a direct-signal file")
    with h5py.File(meta, "r") as f:
        const = {int(np.ravel(f[g].attrs["SVN"])[0]): int(np.ravel(f[g].attrs["GNSSConstellation"])[0])
                 for g in f if g.isdigit()}
    df = cal.read_direct_signal(files[0])
    pairs = df.drop_duplicates("svn")[["svn", "gnss_system"]]
    checked = 0
    for svn, sys_ in pairs.itertuples(index=False):
        if int(svn) in const:
            assert sys_ == {0: "GPS", 2: "Galileo"}[const[int(svn)]], svn
            checked += 1
    assert checked > 10


def test_blackbody_values_and_cadence(gdir):
    files = sorted(gdir.glob("blackbody*.nc"))
    if not files:
        pytest.skip("no blackbody files")
    for p in files:
        df = cal.read_blackbody(p)
        ddm, _ = cal.read_blackbody_ddms(p)
        with h5py.File(p, "r") as f:
            order = np.argsort(f["IntegrationMidPointTime"][()], kind="stable")
            noise = f["DDMPixelValueNoiseWholeDDM"][()][order]
        np.testing.assert_allclose(df["noise_whole_ddm"], noise)
        # product: the noise mean equals the mean of the scaled DDM (DDM / 65535 x scaling)
        np.testing.assert_allclose(ddm.mean(axis=(1, 2))[order], noise, rtol=1e-4)
        assert (df["bb_type"] == df["front_end"]).all()             # BlackbodyType is the front end
        starts = df.groupby("event")["time"].min().sort_values()
        gap = starts.diff().dt.total_seconds().dropna()
        nominal = 6000 if "Zenith" in p.name else 600
        assert gap.min() >= 0.9 * nominal, (p.name, gap.min())
        assert (np.abs(gap / nominal - np.round(gap / nominal)) < 0.05).all()   # multiples of the cadence
