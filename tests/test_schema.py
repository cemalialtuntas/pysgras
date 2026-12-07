import numpy as np
import pandas as pd
import pytest

from pysgras.schema import COLUMN_NAMES, conform, empty_frame


def test_conform_adds_missing_and_orders(points):
    df = conform(points)
    assert tuple(df.columns[: len(COLUMN_NAMES)]) == COLUMN_NAMES
    assert str(df["time"].dtype) == "datetime64[ns, UTC]"
    assert df["prn"].eq(-1).all()
    assert df["nbrcs"].isna().all()


def test_lon_normalized():
    df = pd.DataFrame({"time": ["2026-08-01"], "mission": "m", "sat_id": "s", "granule_id": "g",
                       "sp_lat": [0.0], "sp_lon": [190.0]})
    assert np.isclose(conform(df)["sp_lon"].iloc[0], -170.0)


def test_required_missing():
    with pytest.raises(ValueError):
        conform(pd.DataFrame({"sp_lat": [1.0]}))


def test_empty_frame():
    assert len(empty_frame()) == 0


def test_cci_labels():
    from pysgras.ancillary.landcover import add_cci_labels

    df = pd.DataFrame({"land_type": [10, 210, 190, 999]})
    out = add_cci_labels(df)
    assert out["land_type_group"].tolist() == ["Cropland", "Water", "Urban", "other"]
    assert out["land_type_name"].iloc[1] == "Water bodies"
