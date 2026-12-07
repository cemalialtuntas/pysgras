"""HydroGNSS (ESA Scout, SSTL PDGS) adapter: readers of the Level 1, Level 2 and Level 3 products."""

MISSION = "HydroGNSS"
"""Mission name, the value of the ``mission`` column."""

from pysgras.missions.hydrognss import flags  # noqa: E402
from pysgras.missions.hydrognss.coherent import read_coherent  # noqa: E402
from pysgras.missions.hydrognss.ddm import DDMSet, describe_track, read_ddms  # noqa: E402
from pysgras.missions.hydrognss.inspect import describe, describe_h5  # noqa: E402
from pysgras.missions.hydrognss.l1 import read_l1, read_l1_metadata  # noqa: E402
from pysgras.missions.hydrognss.l2 import read_l2  # noqa: E402
from pysgras.missions.hydrognss.l3 import read_l3  # noqa: E402

__all__ = ["DDMSet", "MISSION", "describe", "describe_h5", "describe_track", "flags", "read_coherent",
           "read_ddms", "read_l1", "read_l1_metadata", "read_l2", "read_l3"]
