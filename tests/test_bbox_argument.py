"""A bbox argument accepts four numbers, an AOI or None."""

import numpy as np
import pandas as pd
import pytest

from pysgras import benchmark
from pysgras.access import mirror
from pysgras.access.catalog import Granule
from pysgras.filters.spatial import AOI, as_bbox
from pysgras.grid.aggregate import aggregate, to_array
from pysgras.grid.ease2 import get_grid

BOX = (112.0, -44.0, 154.0, -10.0)


def test_as_bbox_forms():
    assert as_bbox(None) is None
    assert as_bbox(BOX) == BOX
    assert as_bbox(list(BOX)) == BOX
    assert as_bbox(np.array(BOX)) == BOX
    assert as_bbox(AOI.from_bbox(BOX)) == BOX
    assert as_bbox(AOI.parse("112,-44,154,-10")) == BOX
    assert all(isinstance(v, float) for v in as_bbox([112, -44, 154, -10]))


@pytest.mark.parametrize("bad", [(1.0, 2.0, 3.0), 5.0, "112,-44,154,-10", (1, 2, 3, 4, 5)])
def test_as_bbox_refuses(bad):
    with pytest.raises(ValueError):
        as_bbox(bad)


def test_grid_window_and_array_take_an_aoi():
    grid = get_grid("ease2-25km")
    aoi = AOI.from_bbox(BOX)
    assert grid.window(aoi) == grid.window(BOX)
    assert np.array_equal(grid.cells_in_bbox(aoi), grid.cells_in_bbox(BOX))
    df = pd.DataFrame({"sp_lat": [-25.0, -25.0, -30.0], "sp_lon": [135.0, 135.0, 140.0],
                       "v": [1.0, 3.0, 5.0]})
    agg = aggregate(df, grid, value="v")
    a, win_a = to_array(agg, "v_median", grid, aoi)
    b, win_b = to_array(agg, "v_median", grid, BOX)
    assert win_a == win_b and np.array_equal(a, b, equal_nan=True)
    assert np.nansum(a) == 7.0


def test_one_granule_from_id():
    g = benchmark.granule_from_id("HG2_L1_20260801_H18")
    assert g == mirror.granule_from_id("HG2_L1_20260801_H18") == Granule(g.day, 18, 2)
    for name in ("HG1_L2-SSM_20260801_H18", "L3-SSM_20261001", "nothing"):
        with pytest.raises(ValueError):
            benchmark.granule_from_id(name)
