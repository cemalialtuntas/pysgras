import numpy as np
import pandas as pd

from pysgras.analysis import coverage, revisit, stats
from pysgras.grid.aggregate import aggregate, fill_gaps
from pysgras.grid.ease2 import GRIDS
from pysgras.schema import conform


def test_ease2_origin_cell():
    g = GRIDS["ease2-25km"]
    r, c = g.lonlat_to_rowcol(np.array([0.0]), np.array([0.0]))
    assert (int(r[0]), int(c[0])) == (292, 694)
    lon, lat = g.cell_center(g.cell_id(np.array([30.0]), np.array([39.0])))
    assert abs(lon[0] - 30.0) < 0.3 and abs(lat[0] - 39.0) < 0.3


def test_aggregate_counts(points):
    df = conform(points)
    agg = aggregate(df, "ease2-25km")
    assert agg["count"].sum() == len(df)
    agg2 = aggregate(df, "ease2-25km", value="reflectivity", by=["signal"])
    assert {"reflectivity_median", "signal", "lon", "lat"} <= set(agg2.columns)


def test_cumulative_coverage(points):
    cov = coverage.cumulative_coverage(conform(points), "ease2-25km")
    assert cov["fraction"].is_monotonic_increasing
    assert np.isclose(cov["fraction"].iloc[-1], 1.0)


def test_revisit_merges_pass():
    t = pd.Timestamp("2026-08-01T00:00:00Z")
    times = [t, t + pd.Timedelta("1s"), t + pd.Timedelta("2s"), t + pd.Timedelta("12h")]
    df = conform(pd.DataFrame({"time": times, "mission": "m", "sat_id": "s", "granule_id": "g",
                               "sp_lat": 39.0, "sp_lon": 30.0}))
    v = revisit.visits(df)
    assert len(v) == 2 and v["n_points"].tolist() == [3, 1]
    rs = revisit.revisit_stats(df)
    assert np.isclose(rs["revisit_median_h"].iloc[0], 12.0, atol=0.01)


def test_grouped_stats(points):
    res = stats.grouped(conform(points), "reflectivity", ["signal"])
    assert set(res["signal"]) == {"L1", "L5"} and "iqr" in res.columns


def test_fill_gaps():
    g = GRIDS["ease2-25km"]
    c0 = int(g.cell_id(np.array([134.0]), np.array([-25.0]))[0])
    cells = [c0, c0 + 2, c0 + 3 * g.ncols]                    # two cells with one gap, one cell far below
    agg = pd.DataFrame({"cell": cells, "count": [3, 1, 2], "v": [10.0, 20.0, 5.0]})
    out = fill_gaps(agg, "v", g)
    obs = out[~out["filled"]]
    assert len(obs) == 3
    assert obs.set_index("cell")["v"].to_dict() == {cells[0]: 10.0, cells[1]: 20.0, cells[2]: 5.0}
    mid = out[out["cell"] == c0 + 1].iloc[0]                  # between the two: weighted by the counts
    assert bool(mid["filled"]) and mid["v"] == 12.5 and mid["n_neighbours"] == 2 and mid["count"] == 0
    assert c0 + 3 * g.ncols + 1 in set(out["cell"]) and c0 + 5 not in set(out["cell"])   # one cell only
    assert np.isfinite(out["lon"][out["filled"]]).all() and abs(mid["lat"] + 25.0) < 0.3
    assert fill_gaps(agg, "v", g, weight=None).set_index("cell").loc[c0 + 1, "v"] == 15.0    # equal weights
    only = fill_gaps(agg, "v", g, mask=[c0 + 1])
    assert list(only[only["filled"]]["cell"]) == [c0 + 1]
    wide = fill_gaps(agg, "v", g, max_cells=2)
    assert c0 + 4 in set(wide["cell"]) and len(wide) > len(out)
    assert not fill_gaps(agg, "v", g, max_cells=0)["filled"].any()
    two = pd.DataFrame({"cell": [c0, c0 + 2], "count": [1, 1], "v": [-10.0, -20.0]})
    db = fill_gaps(two, "v", g, db=True)
    assert abs(db.set_index("cell").loc[c0 + 1, "v"] - 10 * np.log10(0.055)) < 1e-9    # mean of linear values

