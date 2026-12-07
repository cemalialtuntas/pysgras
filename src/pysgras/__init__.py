"""PySGRAS: Python toolkit for spaceborne GNSS-R data analysis.

HydroGNSS is the first supported mission. The core (schema, filters, gridding,
analysis) is mission-agnostic; mission-specific access and readers live under
``pysgras.missions``.
"""

__version__ = "0.4.0"

from pysgras import sample  # noqa: E402
from pysgras.io import read_points, read_schema_version, read_table, write_points, write_table  # noqa: E402
from pysgras.schema import COLUMNS, SCHEMA_VERSION, conform, empty_frame  # noqa: E402

__all__ = ["__version__", "COLUMNS", "SCHEMA_VERSION", "conform", "empty_frame", "read_points",
           "read_schema_version", "read_table", "sample", "write_points", "write_table"]
