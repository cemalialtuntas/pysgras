"""Analysis layer: cell values, region series, period difference, matching and metrics (synthetic)."""

import numpy as np
import pandas as pd
import pytest

from pysgras.analysis.collocate import haversine_km, match_grid, match_stations, metrics, metrics_table
from pysgras.analysis.timeseries import (
    add_pass_direction,
    day_of,
    l1_cells,
    period_difference,
    region_series,
    with_cells,
)
from pysgras.grid.ease2 import get_grid
from pysgras.missions.hydrognss.flags import mask_of

G = get_grid("ease2-25km")


def _l1():
    """Two tracks: track 1 ascending with 4 points in one cell (one flagged, one RHCP), track 2 descending."""
    lon0, lat0 = (float(v) for v in G.cell_center(G.cell_id(-98.0, 36.0)))
    t0 = pd.Timestamp("2026-08-01T05:00:00Z")
    rows = []
    for k, (dlat, refl, flag, pol) in enumerate([(-0.02, -10.0, 0, "LHCP"), (0.0, -20.0, 0, "LHCP"),
                                                 (0.02, 0.0, int(mask_of(["low_snr"])), "LHCP"),
                                                 (0.03, 0.0, 0, "RHCP")]):
        rows.append(("HG1_L1_20260801_H06", 1, t0 + pd.Timedelta(seconds=k), lat0 + dlat, lon0, refl, flag,
                     pol))
    for k in range(3):
        rows.append(("HG1_L1_20260801_H18", 2, t0 + pd.Timedelta(hours=12, seconds=k), 38.0 - 0.3 * k,
                     -97.0, -15.0, 0, "LHCP"))
    df = pd.DataFrame(rows, columns=["granule_id", "track_id", "time", "sp_lat", "sp_lon", "reflectivity",
                                     "qflags", "pol"])
    df["qflags"] = df["qflags"].astype("uint64")
    df["signal"], df["sat_id"], df["snr"], df["inc_angle"] = "L1", "HG1", 3.0, 30.0
    df["antenna_gain_db"] = [8.0, 2.0, 8.0, 8.0, 6.0, 6.0, -1.0]
    return df


def test_l1_cells_and_pass_direction():
    pts = add_pass_direction(_l1())
    assert set(pts[pts.track_id == 1]["pass_dir"]) == {"asc"}
    assert set(pts[pts.track_id == 2]["pass_dir"]) == {"desc"}
    cells = l1_cells(pts)
    one = cells[cells.track_id == 1]
    assert len(one) == 1 and one["n_points"].iloc[0] == 2          # flagged and RHCP points left out
    assert one["refl_db"].iloc[0] == pytest.approx(10 * np.log10((0.1 + 0.01) / 2))   # mean of linear values
    assert one["time"].iloc[0] == pd.Timestamp("2026-08-01T05:00:00.5Z")
    assert len(cells[cells.track_id == 2]) == 3 and (cells["cell"] >= 0).all()
    assert abs(one["cell_lat"].iloc[0] - 36.0) < 0.2
    assert one["antenna_gain_db"].iloc[0] == pytest.approx(5.0)
    allpts = l1_cells(pts, exclude=())
    assert allpts[allpts.track_id == 1]["n_points"].iloc[0] == 3
    high = l1_cells(pts, min_gain=5.0)                             # low-gain points left out
    assert high[high.track_id == 1]["n_points"].iloc[0] == 1 and len(high[high.track_id == 2]) == 2
    assert high[high.track_id == 1]["refl_db"].iloc[0] == pytest.approx(-10.0)
    with pytest.raises(KeyError):
        l1_cells(pts.drop(columns="antenna_gain_db"), min_gain=5.0)
    single = add_pass_direction(pts[pts.track_id == 1].head(1))
    assert single["pass_dir"].iloc[0] == "unknown"


def _cells(n_days=20, seed=1):
    rng = np.random.default_rng(seed)
    days = pd.date_range("2026-08-01", periods=n_days, freq="D", tz="UTC")
    lon, lat = G.cell_center(G.cells_in_bbox((-100.0, 35.0, -98.0, 37.0)))
    rows = []
    for i, d in enumerate(days):
        for la, lo in zip(lat, lon, strict=True):
            wet = 0.10 if i < 10 else 0.25
            rows.append((d + pd.Timedelta(hours=6), la, lo, wet + rng.normal(0, 0.005),
                         "3.6" if i < 10 else "3.7"))
    return pd.DataFrame(rows, columns=["time", "cell_lat", "cell_lon", "ssm", "product_version"])


def test_region_series_and_period_difference():
    c = _cells()
    s = region_series(c, "ssm")
    assert len(s) == 20 and s["date"].iloc[0] == pd.Timestamp("2026-08-01")
    assert (s["n"] == s["n"].iloc[0]).all() and s["ssm_median"].iloc[0] == pytest.approx(0.10, abs=0.01)
    assert s["ssm_q75"].iloc[0] >= s["ssm_q25"].iloc[0]
    s5 = region_series(c, "ssm", freq="5D", by=["product_version"])
    assert list(s5["date"].dt.day) == [1, 6, 11, 16]
    assert list(s5["product_version"]) == ["3.6", "3.6", "3.7", "3.7"]
    assert s5["n"].iloc[0] == 5 * s["n"].iloc[0]
    assert len(region_series(c, "ssm", min_count=10_000)) == 0
    shifted = region_series(c, "ssm", freq="5D", origin="2026-07-30")
    assert list(shifted["date"].dt.day) == [30, 4, 9, 14, 19] and shifted["n"].iloc[0] == 3 * s["n"].iloc[0]
    assert day_of(pd.DataFrame({"date": ["2026-08-03"]})).iloc[0] == pd.Timestamp("2026-08-03")
    d = period_difference(c, "ssm", ("2026-08-01", "2026-08-10"), ("2026-08-11", "2026-08-20"))
    assert len(d) == c.groupby(["cell_lat", "cell_lon"]).ngroups and (d["n_a"] == 10).all()
    assert np.allclose(d["diff"], 0.15, atol=0.01)
    assert {"cell", "lat", "lon", "ssm_a", "ssm_b"} <= set(d.columns)
    assert len(period_difference(c, "ssm", ("2026-08-01", "2026-08-10"), ("2026-09-01", "2026-09-10"))) == 0
    assert "cell" in with_cells(c).columns


def test_match_grid_stations_and_metrics():
    c = _cells(n_days=3)
    g36 = get_grid("ease2-36km")
    lon, lat = g36.cell_center(g36.cells_in_bbox((-101.0, 34.0, -97.0, 38.0)))
    ref = pd.concat([pd.DataFrame({"date": pd.Timestamp(day), "lat": lat, "lon": lon, "sm": 0.2 + 0.01 * k,
                                   "recommended": True, "crid": "R1"})
                     for k, day in enumerate(["2026-08-01", "2026-08-03"])], ignore_index=True)
    m = match_grid(c, ref, ["sm", "recommended", "crid"])
    first = m[day_of(m) == "2026-08-01"]
    assert first["ref_sm"].notna().all() and np.allclose(first["ref_sm"], 0.2)
    assert first["ref_dist_km"].max() < 26.0
    assert m[day_of(m) == "2026-08-02"]["ref_sm"].isna().all()          # no reference on that day
    assert np.allclose(m[day_of(m) == "2026-08-03"]["ref_sm"], 0.21) and (first["ref_crid"] == "R1").all()
    assert match_grid(c, ref, ["sm"], max_km=0.001)["ref_sm"].isna().all()
    assert haversine_km(0.0, 0.0, 0.0, 1.0) == pytest.approx(111.195, abs=0.01)

    st = pd.DataFrame({"date": pd.to_datetime(["2026-08-01", "2026-08-02", "2026-08-09"]), "station": "A",
                       "lat": 36.0, "lon": -99.0, "sm_5cm": [0.12, 0.13, 0.14]})
    ms = match_stations(c, st, "ssm", radius_km=40.0)
    assert len(ms) == 2 and (ms["n_cells"] > 1).all() and ms["dist_km_min"].max() < 20.0
    assert ms["ssm_mean"].iloc[0] == pytest.approx(0.10, abs=0.01) and ms["sm_5cm"].tolist() == [0.12, 0.13]
    assert len(match_stations(c, st, "ssm", radius_km=40.0, min_cells=1000)) == 0

    x = np.array([0.1, 0.2, 0.3, np.nan, 0.5])
    y = np.array([0.0, 0.1, 0.2, 0.3, np.nan])
    r = metrics(x, y)
    assert r["n"] == 3 and r["bias"] == pytest.approx(0.1) and r["ubrmsd"] == pytest.approx(0.0, abs=1e-9)
    assert r["r"] == pytest.approx(1.0) and metrics([], [])["n"] == 0
    t = metrics_table(m.dropna(subset=["ref_sm"]), "ssm", "ref_sm", by=["product_version"])
    assert list(t["group"]) == ["all", "3.6"] and t["bias"].iloc[0] == pytest.approx(-0.105, abs=0.01)


def test_map_panels_without_basemap():
    pytest.importorskip("matplotlib")
    import matplotlib

    matplotlib.use("Agg")
    from pysgras.plot.maps import grid_map, map_panels, points

    box = (-100.0, 35.0, -98.0, 37.0)
    d = period_difference(_cells(), "ssm", ("2026-08-01", "2026-08-10"), ("2026-08-11", "2026-08-20"))
    fig, axes = map_panels(box, ncols=2, basemap=False)
    assert len(axes) == 2 and axes[0].get_xlim() == (-100.0, -98.0)
    grid_map(d, "diff", box, ax=axes[0], vmin=-0.2, vmax=0.2, colorbar=False)
    assert len(fig.axes) == 2                                            # no colour bar asked for
    grid_map(d, "diff", box, ax=axes[0], vmin=-0.2, vmax=0.2)
    points(axes[1], [-99.0], [36.0], labels=["A"])
    assert len(fig.axes) == 3 and axes[1].texts[0].get_text() == "A"      # two maps and one colour bar


def test_tracks_by_value_and_map_axes():
    pytest.importorskip("matplotlib")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from pysgras.plot.maps import map_axes, tracks

    box = (-100.0, 35.0, -98.0, 37.0)
    df = pd.DataFrame({"sp_lon": [-99.5, -99.0, -98.5], "sp_lat": [35.5, 36.0, 36.5],
                       "reflectivity": [-30.0, -20.0, -10.0], "sat_id": ["HG1", "HG1", "HG2"]})
    fig = plt.figure()
    a = map_axes(fig, 121, box, basemap=False, sea="#e6eff7")  # a map next to an ordinary plot
    b = fig.add_subplot(122)
    assert a.get_xlim() == (-100.0, -98.0) and a.get_xlabel() == "Longitude (deg)"
    tracks(df, box, color_by="reflectivity", ax=a, cmap="jet", vmin=-25.0, vmax=-15.0,
           label="Reflectivity (dB)")
    assert len(fig.axes) == 3 and fig.axes[2].get_ylabel() == "Reflectivity (dB)"      # colour bar added
    assert a.collections[0].get_array().tolist() == [-30.0, -20.0, -10.0] and a.get_legend() is None
    tracks(df, box, color_by="sat_id", ax=b)                   # classes: one colour and legend entry each
    assert [t.get_text() for t in b.get_legend().get_texts()] == ["HG1", "HG2"]
    plt.close(fig)

