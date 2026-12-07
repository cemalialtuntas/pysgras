from datetime import date, datetime, timezone

from pysgras.access.catalog import Granule, find_file, granules_between
from pysgras.missions.hydrognss.layout import granule_dir


def test_granule_dir():
    assert granule_dir(1, "L1", date(2026, 8, 5), 6) == "HydroGNSS-1/L1A_L1B/2026-08/05/H06"


def test_granule_window_and_id():
    g = Granule(date(2026, 8, 5), 0, 2)
    assert g.id == "HG2_L1_20260805_H00"
    t0, t1 = g.window()
    assert t0 == datetime(2026, 8, 4, 21, tzinfo=timezone.utc)
    assert t1 == datetime(2026, 8, 5, 3, tzinfo=timezone.utc)


def test_granules_between_count():
    gs = list(granules_between("2026-08-01", "2026-08-03", sats=(1, 2)))
    assert len(gs) == 3 * 4 * 2


def test_find_file():
    names = ["DDMs.nc", "metadata_L1_merged.nc", "CoherentMeasurements.nc"]
    assert find_file(names, "l1_metadata") == "metadata_L1_merged.nc"
    assert find_file(names, "ddm") == "DDMs.nc"
    assert find_file(names, "l2_ssm") is None
