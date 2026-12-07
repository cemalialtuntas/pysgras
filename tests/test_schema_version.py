"""Version of the stored table format in the Parquet metadata."""

import warnings

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import pysgras
from pysgras import io
from pysgras.reference._common import write_table as write_reference
from pysgras.schema import SCHEMA_VERSION


def _points(n=4):
    return pd.DataFrame({
        "time": pd.date_range("2026-10-01", periods=n, freq="s", tz="UTC"),
        "mission": "HydroGNSS", "sat_id": "HG1", "granule_id": "HG1_L1_20261001_H00",
        "sp_lat": np.linspace(-30.0, -29.0, n), "sp_lon": np.linspace(130.0, 131.0, n),
    })


def _meta(path):
    return pq.read_schema(str(path)).metadata


def test_version_format():
    major, minor = SCHEMA_VERSION.split(".")
    assert int(major) >= 1 and int(minor) >= 0
    assert pysgras.SCHEMA_VERSION == SCHEMA_VERSION


def test_write_points_stores_versions(tmp_path):
    f = io.write_points(_points(), tmp_path, "g", "HydroGNSS", "HG1", 2026, 10)
    assert io.read_schema_version(f) == SCHEMA_VERSION
    assert io.read_schema_version(tmp_path) == SCHEMA_VERSION            # folder: first file
    assert _meta(f)[io.PACKAGE_VERSION_KEY].decode() == pysgras.__version__
    assert io.read_granule_attrs(f) == {}
    g = io.write_points(_points(), tmp_path, "h", "HydroGNSS", "HG1", 2026, 10, metadata={"version": "1.4"})
    assert io.read_granule_attrs(g) == {"version": "1.4"}
    assert io.read_schema_version(g) == SCHEMA_VERSION


def test_write_table_and_reference_tables(tmp_path):
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    f = io.write_table(df, tmp_path / "sub" / "t.parquet", metadata={"k": 1})
    assert io.read_schema_version(f) == SCHEMA_VERSION
    assert io.read_granule_attrs(f) == {"k": 1}
    pd.testing.assert_frame_equal(pd.read_parquet(f), df, check_dtype=False)
    assert not list(f.parent.glob(".*"))                                  # no temporary file left
    r = write_reference(df, tmp_path / "ref" / "r.parquet")
    assert io.read_schema_version(r) == SCHEMA_VERSION
    pd.testing.assert_frame_equal(io.read_table(r), df, check_dtype=False)


def test_file_without_version_reads_silently(tmp_path):
    f = tmp_path / "old.parquet"
    _points().to_parquet(f, index=False)                                  # as PySGRAS 0.4 wrote tables
    assert io.read_schema_version(f) is None
    assert io.read_schema_version(tmp_path / "empty") is None
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert len(io.read_table(f)) == 4


def test_newer_major_version_warns(tmp_path):
    f = io.write_points(_points(), tmp_path, "g", "HydroGNSS", "HG1", 2026, 10)
    table = pq.read_table(f)
    meta = dict(table.schema.metadata)
    major = int(SCHEMA_VERSION.split(".")[0])
    meta[io.SCHEMA_VERSION_KEY] = f"{major + 1}.0".encode()
    pq.write_table(pa.Table.from_arrays(table.columns, schema=table.schema.with_metadata(meta)), f)
    with pytest.warns(UserWarning, match="newer"):
        assert len(io.read_points(tmp_path)) == 4
    with pytest.warns(UserWarning, match="newer"):
        io.read_table(f)
    meta[io.SCHEMA_VERSION_KEY] = f"{major}.9".encode()                   # newer minor: no warning
    pq.write_table(pa.Table.from_arrays(table.columns, schema=table.schema.with_metadata(meta)), f)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert len(io.read_points(tmp_path)) == 4
