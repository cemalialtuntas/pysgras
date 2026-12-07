"""Extraction of point and product tables for an area and a period, from the server or the mirror."""

from pysgras.pipeline.extract import (
    download_granule,
    read_local_granule,
    read_remote_coherent,
    read_remote_ddms,
    read_remote_granule,
    remote_metadata_path,
)
from pysgras.pipeline.products import get_spec, run_product_extract
from pysgras.pipeline.runner import run_extract, run_index

__all__ = ["download_granule", "get_spec", "read_local_granule", "read_remote_coherent", "read_remote_ddms",
           "read_remote_granule", "remote_metadata_path", "run_extract", "run_index", "run_product_extract"]
