import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def points():
    """Small synthetic canonical table over western Türkiye."""
    rng = np.random.default_rng(0)
    n = 500
    t0 = pd.Timestamp("2026-08-01T06:00:00Z")
    return pd.DataFrame(
        {
            "time": t0 + pd.to_timedelta(np.sort(rng.uniform(0, 5 * 86400, n)), unit="s"),
            "mission": "HydroGNSS",
            "sat_id": rng.choice(["HG1", "HG2"], n),
            "granule_id": "synthetic",
            "sp_lat": rng.uniform(37.0, 40.0, n),
            "sp_lon": rng.uniform(27.0, 31.0, n),
            "signal": rng.choice(["L1", "L5"], n),
            "pol": rng.choice(["LHCP", "RHCP"], n),
            "reflectivity": rng.normal(-15, 4, n),
            "inc_angle": rng.uniform(0, 70, n),
            "snr": rng.normal(5, 2, n),
            "qflags": rng.integers(0, 4, n).astype("uint64"),
        }
    )
