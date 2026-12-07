import numpy as np
import pandas as pd

from pysgras.missions.hydrognss.ddm import read_ddms
from pysgras.testing import make_ddm_file as _make
from pysgras.testing import make_ddm_metadata_file as _make_meta


def test_read_selected_ddms(tmp_path):
    f = tmp_path / "DDMs.nc"
    _make(f)
    want = [pd.Timestamp("2026-08-01T00:01:42Z"), pd.Timestamp("2026-08-01T00:01:44.2Z")]
    d = read_ddms(str(f), 3, 0, times=want)
    assert d.ddm.shape == (2, 52, 20)
    assert d.ddm[0, 25, 10] == 120 and d.ddm[1, 25, 10] == 140
    assert d.attrs["signal"] == "GPS_L1" and d.attrs["DelayResolution"] == 226.4
    norm = d.normalized()
    assert abs(norm[0, 0, 0]) < 1e-9 and np.isclose(norm[1, 25, 10], 0.4)


def test_metadata_scaling_and_axes(tmp_path):
    f, m = tmp_path / "DDMs.nc", tmp_path / "metadata_L1_merged.nc"
    _make(f)
    _make_meta(m)
    d = read_ddms(str(f), 3, 0, metadata=str(m))
    assert d.scaled and d.ddm.shape == (6, 52, 20)
    assert np.isclose(d.ddm[2, 0, 0], 100 * 3)            # 100 / 65535 x (3 x 65535)
    assert np.allclose(d.sp_row(), [25.2, 25.2, 24.2, 25.2, 25.2, 25.2])
    assert d.noise_rows().tolist() == [20, 20, 19, 20, 20, 20]
    hz = d.doppler_hz()
    assert hz[0] == -10 * 125 + 64 and hz[-1] == 9 * 125 + 64 and hz.size == 20
    rel = d.delay_ns(relative=True)
    assert rel.shape == (6, 52) and np.isclose(rel[0, 25], (25 - 25.2) * 226.4)
    norm = d.normalized()
    assert abs(norm[0, 0, 0]) < 1e-9 and np.isclose(norm[1, 25, 10], 0.1)


def test_power_db_and_ddm_plot(tmp_path):
    import pytest

    pytest.importorskip("matplotlib")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from pysgras.plot.ddm import ddm_arrays, ddm_map
    from pysgras.plot.maps import shared_colorbar

    f = tmp_path / "DDMs.nc"
    _make(f)
    d = read_ddms(str(f), 3, 0)
    db = d.power_db(noise_rows=10)
    assert db.shape == (6, 52, 20) and abs(db[0, 0, 0]) < 1e-6           # the noise floor is 0 dB
    assert abs(db[5, 25, 10] - 10 * np.log10(1.5)) < 1e-5                # peak 150 over a floor of 100
    a = ddm_arrays(d, 5)
    assert a["pn_db"].shape == (52, 20) and a["doppler_hz"].shape == (20,)
    assert abs(a["delay_us"][25]) < 1e-9 and abs(a["delay_us"][26] - 0.2264) < 1e-6      # from the peak row
    fig, axes = plt.subplots(1, 2)
    for ax in axes:
        ddm_map(**a, ax=ax, vmax=1.0, colorbar=False)
    assert len(fig.axes) == 2 and axes[0].get_xlabel() == "Doppler (kHz)"
    shared_colorbar(axes, label="P / N (dB)", extend="max")
    assert len(fig.axes) == 3 and fig.axes[2].get_ylabel() == "P / N (dB)"
    one = ddm_map(a["pn_db"])                                            # pixel axes and an own colour bar
    assert one.get_ylabel() == "Delay pixel" and len(one.figure.axes) == 2
    plt.close("all")

