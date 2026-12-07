import numpy as np
import pytest

from pysgras.filters import quality
from pysgras.filters.spatial import AOI, bbox_mask, clip
from pysgras.missions.hydrognss.flags import BIT, any_set, mask_of
from pysgras.schema import conform


def test_bbox_mask_antimeridian():
    lat = np.array([0, 0, 0])
    lon = np.array([170, -170, 0])
    m = bbox_mask(lat, lon, (160, -10, -160, 10))
    assert m.tolist() == [True, True, False]


def test_aoi_parse():
    assert AOI.parse("turkiye").bbox[0] == pytest.approx(25.5)
    assert AOI.parse("27,37,31,40").bbox == (27.0, 37.0, 31.0, 40.0)


def test_polygon_clip(points):
    shapely = pytest.importorskip("shapely")
    from shapely.geometry import box

    aoi = AOI(bbox=(27, 37, 29, 39), geometry=box(27, 37, 29, 39))
    out = clip(conform(points), aoi)
    assert len(out) > 0 and out["sp_lon"].max() <= 29 and out["sp_lat"].min() >= 37
    assert shapely is not None


def test_flags():
    q = np.array([0, 1 << BIT["rfi"], 1 << BIT["low_quality"]], dtype=np.uint64)
    assert any_set(q, ["rfi"]).tolist() == [False, True, False]
    assert int(mask_of(["low_quality", "low_snr"])) == 0b11


def test_quality_report(points):
    df = conform(points)
    rep = quality.report(df, "default")
    assert "total" in rep["criterion"].values
    kept = quality.apply(df, "default")
    assert len(kept) == len(df) - rep.loc[rep.criterion == "total", "n_rejected"].iloc[0]


def test_presets_exist():
    assert {"none", "default", "lenient", "px", "coherence"} <= set(quality.PRESETS)


def test_max_values_and_psr_mask(points):
    df = conform(points).iloc[:4].copy()
    df["coherence"] = [3.0, 1.0, 2.5, 4.0]
    df["psr_peak_offset"] = [0.0, 1.0, 5.0, 2.0]
    q = np.zeros(4, dtype=np.uint64)
    q[3] = np.uint64(1 << BIT["psr_bad"])
    df["qflags"] = q
    df["inc_angle"] = 30.0
    kept = quality.apply(df, "coherence")
    assert kept["coherence"].tolist() == [3.0, 1.0]
    with pytest.warns(UserWarning):
        quality.apply(df.drop(columns="psr_peak_offset"), "coherence")


def test_snow_ice_labels():
    import pandas as pd

    from pysgras.ancillary.landcover import add_snow_ice_labels

    out = add_snow_ice_labels(pd.DataFrame({"snow_ice": [0, 2, 4, 9]}))
    assert out["snow_ice_name"].astype(str).tolist() == [
        "outside coverage", "land without snow", "snow-covered land", "unknown"]
