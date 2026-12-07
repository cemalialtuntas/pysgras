"""L2/L3 product pipeline: layout, mirror ids, extraction from a local mirror (no server)."""

from datetime import date

import pandas as pd
import pytest

from pysgras.access import mirror
from pysgras.access.catalog import Granule, L3Item, l3_items_between
from pysgras.cli import build_parser
from pysgras.config import Settings
from pysgras.filters.spatial import AOI
from pysgras.missions.hydrognss import layout
from pysgras.pipeline.products import get_spec, run_product_extract, table_name

from .test_l2_reader import _si, _ssm
from .test_l3_reader import _ssm as _l3_ssm


def test_layout_and_ids():
    g = Granule(date(2026, 8, 1), 6, 1, "L2-SI")
    assert g.id == "HG1_L2-SI_20260801_H06" and g.remote_dir == "HydroGNSS-1/L2OP-SI/2026-08/01/H06"
    assert L3Item(date(2026, 10, 2), "L3-FT").remote_dir == "L3Products/FT/2026-10/02"
    fb = L3Item(date(2026, 10, 1), "L3-FB")
    assert fb.id == "L3-FB_202610" and fb.remote_dir == "L3Products/FB/2026-10"
    assert [i.id for i in l3_items_between("L3-FB", "2026-08-15", "2026-10-03")] == \
        ["L3-FB_202608", "L3-FB_202609", "L3-FB_202610"]
    assert len(list(l3_items_between("L3-SSM", "2026-08-01", "2026-08-03"))) == 3
    from pysgras.access.catalog import find_file
    assert find_file(["L3OP-FB_Emanuele.nc", "L3OP-FB.nc"], "l3_fb") == "L3OP-FB.nc"
    assert find_file(["L2OP_SI.nc"], "l2_si") == "L2OP_SI.nc"
    assert "L3-FT" in layout.L3_PRODUCT_DIRS


def test_mirror_ids_and_kinds():
    g = mirror.granule_from_id("HG2_L2-SWS_20261001_H18")
    assert g == Granule(date(2026, 10, 1), 18, 2, "L2-SWS")
    assert mirror.granule_from_id("L3-FB_202610") == L3Item(date(2026, 10, 1), "L3-FB")
    assert mirror.granule_from_id("L3-SSM_20261001") == L3Item(date(2026, 10, 1), "L3-SSM")
    assert mirror.granule_from_id("HG1_L1_20260801_H06").product == "L1"
    assert mirror.expand_kinds(["l2-ssm", "l3"]) == ["l2_ssm", "l3_ssm", "l3_ft", "l3_fb"]
    assert mirror.kind_product("l2_si") == "L2-SI" and mirror.kind_product("l1_metadata") == "L1"


def test_extract_l2_from_mirror(tmp_path):
    mdir, out = tmp_path / "raw", tmp_path / "out"
    gdir = mdir / "HG1_L2-SSM_20260801_H06"
    gdir.mkdir(parents=True)
    _ssm(gdir / "L2OP-SSM.nc", "3.6")
    kw = dict(sats=(1,), settings=Settings(), download=False, mirror_dir=mdir, index_dir=None)
    c = run_product_extract("l2-ssm", "2026-08-01", "2026-08-01", AOI.parse("global"), out, **kw)
    assert c["done"] == 1 and c["not_mirrored"] == 3
    df = pd.read_parquet(out / "l2_ssm")
    assert len(df) == 6 and df["ssm"].notna().all()           # empty rows dropped by default
    c2 = run_product_extract("l2-ssm", "2026-08-01", "2026-08-01", AOI.parse("global"), out, **kw)
    assert c2["done"] == 0                                    # resumed from the manifest
    run_product_extract("l2-ssm", "2026-08-01", "2026-08-01", AOI.parse("global"), out, keep_empty=True,
                        force=True, **kw)
    assert len(pd.read_parquet(out / "l2_ssm")) == 10


def test_extract_l2_si_tables_and_aoi(tmp_path):
    mdir, out = tmp_path / "raw", tmp_path / "out"
    gdir = mdir / "HG1_L2-SI_20260801_H06"
    gdir.mkdir(parents=True)
    _si(gdir / "L2OP_SI.nc")
    kw = dict(sats=(1,), settings=Settings(), download=False, mirror_dir=mdir, index_dir=None)
    c = run_product_extract("l2-si", "2026-08-01", "2026-08-01", AOI.from_bbox((19, 9, 23, 13)), out,
                            table="high", **kw)
    assert c["done"] == 1 and table_name(get_spec("l2-si"), "high") == "l2_si_high"
    assert len(pd.read_parquet(out / "l2_si_high")) > 0
    with pytest.raises(ValueError):
        run_product_extract("l2-ssm", "2026-08-01", "2026-08-01", AOI.parse("global"), out,
                            table="high", **kw)


def test_extract_l3_ssm_and_ft(tmp_path):
    import h5py
    import numpy as np
    import xarray as xr

    mdir, out = tmp_path / "raw", tmp_path / "out"
    d = mdir / "L3-SSM_20260801"
    d.mkdir(parents=True)
    _l3_ssm(d / "L3OP-SSM.nc")
    kw = dict(settings=Settings(), download=False, mirror_dir=mdir, index_dir=None)
    c = run_product_extract("l3-ssm", "2026-08-01", "2026-08-02", AOI.parse("global"), out, **kw)
    assert c == {"done": 1, "empty": 0, "missing": 0, "failed": 0, "not_mirrored": 1, "skipped_index": 0,
                 "downloaded_mb": 0.0}
    assert len(pd.read_parquet(out / "l3_ssm")) == 3
    ft = mdir / "L3-FT_20260801"
    ft.mkdir()
    with h5py.File(ft / "L3OP-FT.nc", "w") as f:
        f.attrs["L3 ProcessorName"] = "HydroGNSS L3 Soil freeze and thaw processor"
        f.attrs["L3 ProcessorVersion"] = "v6.2.0"
        f["x"] = f["y"] = np.array([-25000.0, 0.0, 25000.0])
        f["date"] = np.array([740195], dtype="uint32")
        for v in ("FreezeThawState", "FreezeThawStateChannelL5E5", "QualityFlag", "QualityFlagChannelL5E5",
                  "dnum", "dnumChannelL5E5"):
            f[v] = np.ones((3, 3), dtype="uint8")
    c = run_product_extract("l3-ft", "2026-08-01", "2026-08-01", AOI.parse("global"), out, **kw)
    assert c["done"] == 1
    ds = xr.open_dataset(out / "l3_ft" / "L3-FT_20260801.nc")
    assert float(ds["ft_state"][1, 1]) == 1.0 and "lat" in ds.coords
    ds.close()


def test_extract_l2_skips_granules_outside_aoi_by_track_index(tmp_path):
    from pysgras.access import trackindex as ti

    mdir, out, idx = tmp_path / "raw", tmp_path / "out", tmp_path / "index"
    gdir = mdir / "HG1_L2-SI_20260801_H06"
    gdir.mkdir(parents=True)
    _si(gdir / "L2OP_SI.nc")
    track = {"track_id": 0, "n": 3, "n_valid": 3, "lat_min": 10.0, "lat_max": 12.0, "lon_lo": 20.0,
             "lon_hi": 22.0, **ti.track_path([10.0, 11.0, 12.0], [20.0, 21.0, 22.0], step=1)}

    def index(hour, complete=True):
        ti.save(ti.index_path(idx, Granule(date(2026, 8, 1), hour, 1)), {"000000": track},
                {"complete": complete})

    index(0)                    # complete index, far from the AOI below: skipped, no file needed
    index(6)                    # mirrored granule
    index(12, complete=False)   # partial index: not trusted
    kw = dict(sats=(1,), settings=Settings(), download=False, mirror_dir=mdir, index_dir=idx)
    far = AOI.from_bbox((100, -40, 110, -30))
    c = run_product_extract("l2-si", "2026-08-01", "2026-08-01", far, out / "far", **kw)
    assert c["skipped_index"] == 2 and c["not_mirrored"] == 2 and c["done"] == 0
    c = run_product_extract("l2-si", "2026-08-01", "2026-08-01", far, out / "far", **kw)
    assert c["skipped_index"] == 0                             # skipped granules are final in the manifest
    near = AOI.from_bbox((19, 9, 23, 13))
    c = run_product_extract("l2-si", "2026-08-01", "2026-08-01", near, out / "near", **kw)
    assert c["done"] == 1 and c["skipped_index"] == 0 and c["not_mirrored"] == 3
    c = run_product_extract("l2-si", "2026-08-01", "2026-08-01", far, out / "high", table="high", **kw)
    assert c["skipped_index"] == 0 and c["empty"] == 1         # 25 Hz table: read, never skipped
    assert parse_no_index().no_index


def parse_no_index():
    return build_parser().parse_args(["extract", "--product", "l2-ssm", "--start", "2026-08-01", "--end",
                                      "2026-08-01", "--aoi", "global", "--out", "x", "--no-index"])


def test_cli_parses_product_options():
    a = build_parser().parse_args(["extract", "--product", "l2-si", "--table", "high",
                                   "--start", "2026-08-01",
                                   "--end", "2026-08-02", "--aoi", "turkiye", "--out", "x", "--keep-empty"])
    assert a.product == "l2-si" and a.table == "high" and a.keep_empty
    a = build_parser().parse_args(["read", "--product", "l3-ft", "--date", "2026-10-02"])
    assert a.product == "l3-ft" and not a.keep_empty
    a = build_parser().parse_args(["mirror", "--kinds", "l2", "l3-fb", "--start", "2026-08-01",
                                   "--end", "2026-08-01"])
    assert a.kinds == ["l2", "l3-fb"]
