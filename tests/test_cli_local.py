"""Commands that work on local files, and small helpers without a test of their own."""

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

import pysgras
from pysgras.analysis import coverage, stats
from pysgras.cli import main
from pysgras.filters.spatial import AOI
from pysgras.missions.hydrognss.inspect import describe
from tests.test_calibration import _blackbody, _direct
from tests.test_coherent import BOX, _add_coherent
from tests.test_l1_reader import _make
from tests.test_l2_reader import _ssm

AOI_TEXT = ",".join(str(v) for v in BOX)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    for name in ("PYSGRAS_CONFIG", "PYSGRAS_SFTP_USER", "PYSGRAS_SFTP_PASSWORD", "PYSGRAS_INDEX_DIR",
                 "PYSGRAS_MIRROR_DIR"):
        monkeypatch.delenv(name, raising=False)
    f = tmp_path / "pysgras.toml"
    f.write_text(
        '[sftp]\nhost = "127.0.0.1"\nport = 9\nuser = "someone"\npassword = "secret-word"\n'
        f'[run]\nindex_dir = "{(tmp_path / "index").as_posix()}"\n'
        f'mirror_dir = "{(tmp_path / "mirror").as_posix()}"\n',
        encoding="utf-8")
    return ["--config", str(f)]


@pytest.fixture
def l1_file(tmp_path):
    f = tmp_path / "HG1_L1_20260801_H00" / "metadata_L1_merged.nc"
    f.parent.mkdir()
    _make(f)
    _add_coherent(f)
    return f


def test_config_masks_the_password(cfg, capsys):
    assert main([*cfg, "config"]) == 0
    text = capsys.readouterr().out
    assert "someone" in text and "secret-word" not in text and "***" in text


def test_inspect_read_and_timecheck_of_a_local_file(cfg, l1_file, tmp_path, capsys):
    assert main([*cfg, "inspect", str(l1_file), "--tracks", "2"]) == 0
    text = capsys.readouterr().out
    assert "root variables:" in text and "ReceiverSubSatLatitude" in text and "/000001" in text
    assert describe(str(l1_file), max_tracks=0).count("/00000") == 0

    out = tmp_path / "points.parquet"
    assert main([*cfg, "-v", "read", str(l1_file), f"--aoi={AOI_TEXT}", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "20 points" in text and "by signal / pol / gnss_system:" in text
    assert pq.read_table(out).num_rows == 20 and pysgras.read_schema_version(out) == pysgras.SCHEMA_VERSION
    assert main([*cfg, "read", str(l1_file), f"--aoi={AOI_TEXT}", "--no-prefilter", "--buffer-deg", "5"]) == 0
    assert "20 points" in capsys.readouterr().out
    assert main([*cfg, "read", str(l1_file), f"--aoi={AOI_TEXT}", "--coherent", "--channels", "0"]) == 0
    assert "coherent samples (25 Hz)" in capsys.readouterr().out
    assert main([*cfg, "timecheck", str(l1_file)]) == 0


def test_read_of_a_level2_file_with_quality(cfg, tmp_path, capsys):
    f = tmp_path / "L2OP-SSM.nc"
    _ssm(f)
    out = tmp_path / "ssm.parquet"
    assert main([*cfg, "read", str(f), "--product", "l2-ssm", "--quality", "default", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "quality preset 'default'" in text and "kept" in text and out.is_file()
    assert main([*cfg, "read", "--product", "l2-ssm"]) == 2


def test_calib_command(cfg, tmp_path, capsys):
    folder = tmp_path / "HG1_L1_20260801_H00"
    folder.mkdir()
    _direct(folder / "directSignalPowerL1E1.nc")
    _blackbody(folder / "blackbodyNadirL1E1LHCP.nc")
    out = tmp_path / "calib"
    assert main([*cfg, "calib", str(folder), "--out", str(out)]) == 0
    assert "directSignalPowerL1E1.nc" in capsys.readouterr().out
    assert len(list(out.glob("*.parquet"))) == 2
    (tmp_path / "none").mkdir()
    assert main([*cfg, "calib", str(tmp_path / "none")]) == 1
    assert main([*cfg, "calib", str(tmp_path / "no_such_file.nc")]) == 1
    assert "not found" in capsys.readouterr().out


def test_index_status_passes_and_usage_errors(cfg, tmp_path, capsys):
    assert main([*cfg, "index", "--status"]) == 0
    assert "no index in" in capsys.readouterr().out
    assert main([*cfg, "index"]) == 2
    assert main([*cfg, "index", "--update"]) == 2                    # nothing indexed yet
    assert main([*cfg, "passes", f"--aoi={AOI_TEXT}", "--start", "2026-08-01", "--end", "2026-08-02"]) == 0
    assert "no indexed track" in capsys.readouterr().out
    assert main([*cfg, "mirror", "--status"]) == 0
    assert "is empty" in capsys.readouterr().out


def test_benchmark_command_local_cases(cfg, l1_file, tmp_path, capsys):
    out = tmp_path / "bench.csv"
    assert main([*cfg, "benchmark", "--cases", "local", "--local", str(l1_file), "--out", str(out),
                 "--repeat", "1", "--sizes", "4", "--center", "32", "39"]) == 0
    assert out.is_file() and out.with_suffix(".json").is_file()
    with pytest.raises(SystemExit):
        main([*cfg, "benchmark", "--cases", "nothing"])


def test_coverage_and_statistics_helpers():
    t = pd.date_range("2026-10-01", periods=40, freq="6h", tz="UTC")
    df = pd.DataFrame({"time": t, "sp_lat": np.linspace(-30.0, -20.0, 40),
                       "sp_lon": np.linspace(130.0, 140.0, 40), "v": np.arange(40.0),
                       "sat_id": ["HG1", "HG2"] * 20})
    aoi = AOI.from_bbox((129.0, -31.0, 141.0, -19.0))
    cells = coverage.target_cells("ease2-25km", aoi)
    assert len(cells) > 100
    cov = coverage.cumulative_coverage(df, "ease2-25km", cells, freq="1D")
    assert cov["fraction"].is_monotonic_increasing and cov["fraction"].iloc[-1] > 0
    days = coverage.days_to_fraction(cov, fractions=(cov["fraction"].iloc[0], 2.0))
    assert np.isnan(days[2.0]) and days[cov["fraction"].iloc[0]] >= 0
    assert set(coverage.density(df, "ease2-25km").columns) >= {"cell", "count"}
    g = stats.grouped(df, "v", ["sat_id"])
    assert list(g["count"]) == [20, 20] and {"q05", "q95", "iqr"} <= set(g.columns)
    m = stats.monthly(df, "v")
    assert m["month"].tolist() == ["2026-10"] and int(m["count"].iloc[0]) == 40


def test_by_class_plot():
    pytest.importorskip("matplotlib")
    import matplotlib

    matplotlib.use("Agg")
    from pysgras.plot import by_class

    rng = np.random.default_rng(1)
    df = pd.DataFrame({"v": rng.normal(size=300), "k": np.repeat(["a", "b", "c"], 100)})
    df.loc[df["k"] == "c", "v"] = np.nan                               # too few values: left out
    ax = by_class(df, "v", "k", min_count=50, label="value")
    assert [t.get_text() for t in ax.get_xticklabels()] == ["a", "b"] and ax.get_ylabel() == "value"
    ax2 = by_class(df, "v", "k", order=["b", "a"], kind="violin")
    assert [t.get_text() for t in ax2.get_xticklabels()] == ["b", "a"]
