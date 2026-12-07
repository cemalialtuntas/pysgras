from pysgras.access.manifest import Manifest
from pysgras.io import read_granule_attrs, read_points, read_table, write_points
from pysgras.schema import conform


def test_parquet_roundtrip(tmp_path, points):
    df = conform(points)
    for sat in ("HG1", "HG2"):
        sub = df[df["sat_id"] == sat]
        write_points(sub, tmp_path, f"{sat}_test", "HydroGNSS", sat, 2026, 8)
    back = read_points(tmp_path)
    assert len(back) == len(df)
    l1 = read_points(tmp_path, signal="L1", sat_id="HG1")
    assert set(l1["signal"]) == {"L1"} and set(l1["sat_id"]) == {"HG1"}
    sub = read_points(tmp_path, start="2026-08-02", end="2026-08-03")
    assert sub["time"].min() >= df["time"].min()


def test_granule_attrs_roundtrip(tmp_path, points):
    df = conform(points)
    meta = {"L1b_ProcessorVersion": "1.4.4.0", "LowSNRThreshold": 0.5}
    p = write_points(df, tmp_path, "g", "HydroGNSS", "HG1", 2026, 8, metadata=meta)
    assert read_granule_attrs(p) == meta
    p2 = write_points(df, tmp_path, "g2", "HydroGNSS", "HG1", 2026, 8)
    assert read_granule_attrs(p2) == {}
    assert len(read_points(tmp_path)) == 2 * len(df)


def test_manifest(tmp_path):
    m = Manifest(tmp_path / "m.sqlite")
    m.mark("a", "done", 10)
    m.mark("b", "failed", message="x")
    assert m.finished(retry_failed=True) == {"a"}
    assert m.finished(retry_failed=False) == {"a", "b"}
    assert m.summary() == {"done": 1, "failed": 1}
    m.close()


def test_read_table_merges_columns_of_all_files(tmp_path):
    """Files of two product versions: the columns of the later version must not be dropped."""
    import pandas as pd

    old = pd.DataFrame({"time": pd.to_datetime(["2026-08-01T05:00:00Z"]), "ssm": [0.1], "q": [True]})
    new = pd.DataFrame({"time": pd.to_datetime(["2026-10-01T05:00:00Z"]), "ssm": [0.2], "q": [False],
                        "l1_low_quality": [True], "n_sp_l5": [3]})
    for df, month, name in ((old, 8, "a"), (new, 10, "b")):
        d = tmp_path / "mission=HydroGNSS" / "sat_id=HG1" / "year=2026" / f"month={month:02d}"
        d.mkdir(parents=True)
        df.to_parquet(d / f"{name}.parquet", index=False)
    assert "l1_low_quality" not in pd.read_parquet(tmp_path).columns      # the silent loss
    t = read_table(tmp_path).sort_values("time").reset_index(drop=True)
    assert {"l1_low_quality", "n_sp_l5", "sat_id", "month"} <= set(t.columns) and len(t) == 2
    assert pd.isna(t["l1_low_quality"].iloc[0]) and bool(t["l1_low_quality"].iloc[1])
    assert str(t["l1_low_quality"].dtype) == "boolean" and t["n_sp_l5"].iloc[1] == 3
    assert list(read_table(tmp_path, columns=["ssm"]).columns) == ["ssm"]
    one = tmp_path / "mission=HydroGNSS" / "sat_id=HG1" / "year=2026" / "month=08" / "a.parquet"
    assert len(read_table(one)) == 1

