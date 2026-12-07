"""Access to the HydroGNSS server and to local copies: catalog, SFTP, track index, mirror, manifest."""

from typing import TYPE_CHECKING

from pysgras.access import mirror, trackindex
from pysgras.access.catalog import Granule, L3Item, find_file, granules_between, l3_items_between
from pysgras.access.manifest import Manifest
from pysgras.access.remotefile import BlockCacheFile

if TYPE_CHECKING:  # for type checkers and the API reference; at run time see __getattr__ below
    from pysgras.access.sftp import SFTPClient

__all__ = ["BlockCacheFile", "Granule", "L3Item", "Manifest", "SFTPClient", "find_file", "granules_between",
           "l3_items_between", "mirror", "trackindex"]


def __getattr__(name: str):
    # SFTPClient loads paramiko: imported on first use, so local work does not pay for it
    if name == "SFTPClient":
        from pysgras.access.sftp import SFTPClient

        return SFTPClient
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
