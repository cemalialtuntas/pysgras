"""HydroGNSS User FTP directory layout (PDGS Product Manual v5, Section 7).

Folders: ``<root>/HydroGNSS-<n>/<product dir>/<yyyy-MM>/<dd>/H<hh>/``.
L1 and L2 data are split into 6-hour granules named by the centre hour
(H00, H06, H12, H18); each covers centre +/- 3 h.
"""

from __future__ import annotations

from datetime import date

__all__ = ["granule_dir", "l3_dir", "month_dir"]

GRANULE_HOURS = (0, 6, 12, 18)
GRANULE_HALF_WIDTH_H = 3

SAT_DIR = "HydroGNSS-{sat}"
L3_DIR = "L3Products"

PRODUCT_DIRS = {
    "L1": "L1A_L1B",  # server name (manual v5 writes L1A-L1B)
    "L2-SSM": "L2OP-SSM",
    "L2-FT": "L2OP-FT",
    "L2-SI": "L2OP-SI",
    "L2-FB": "L2OP-FB",
    "L2-SWS": "L2OP-SWS",
}

# Glob patterns tried in order; real names are confirmed against a live listing.
FILE_PATTERNS = {
    "l1_metadata": ["*metadata_L1_merged*.nc", "*metadata_L1*.nc"],
    "ddm": ["*DDMs*.nc"],
    "coherent": ["*CoherentMeasurements*.nc"],
    "direct_l1": ["*directSignalPowerL1E1*.nc"],
    "direct_l5": ["*directSignalPowerL5E5*.nc"],
    "blackbody": ["*blackbody*.nc"],
    "bb_nadir_l1_lhcp": ["*blackbodyNadirL1E1LHCP*.nc"],
    "bb_nadir_l1_rhcp": ["*blackbodyNadirL1E1RHCP*.nc"],
    "bb_nadir_l5_lhcp": ["*blackbodyNadirL5E5LHCP*.nc"],
    "bb_nadir_l5_rhcp": ["*blackbodyNadirL5E5RHCP*.nc"],
    "bb_zenith_l1": ["*blackbodyZenithL1E1*.nc", "*blackbodyZenithE1L1*.nc"],   # PM5 uses both names
    "bb_zenith_l5": ["*blackbodyZenithL5E5*.nc", "*blackbodyZenithE5L5*.nc"],
    # L2 and L3 names as on the server (inventory 2026-11-29, notes/10_l2_inventory.md)
    "l2_ssm": ["L2OP-SSM.nc", "*L2OP-SSM*.nc"],
    "l2_ft": ["L2OP-FT.nc", "*L2OP-FT*.nc", "*L2FT*.nc"],
    "l2_si": ["L2OP_SI.nc", "*L2OP_SI*.nc", "*L2OP-SI*.nc"],
    "l2_fb": ["L2OP-FB.nc", "*L2OP-FB*.nc"],
    "l2_sws": ["L2OP_SWS.nc", "*L2OP_SWS*.nc", "*L2OP-SWS*.nc"],
    # exact names only: L3Products/FB/2026-05 also holds *_Emanuele.nc and *_original.nc copies
    "l3_ssm": ["L3OP-SSM.nc"],
    "l3_ft": ["L3OP-FT.nc"],
    "l3_fb": ["L3OP-FB.nc"],
}

# L3 folders under L3Products/: daily (yyyy-MM/dd) for SSM and FT, monthly (yyyy-MM) for FB
L3_PRODUCT_DIRS = {"L3-SSM": "L3OP-SSM", "L3-FT": "FT", "L3-FB": "FB"}
L3_MONTHLY = ("L3-FB",)


def granule_dir(sat: int, product: str, day: date, hour: int) -> str:
    """Folder of one granule on the server: ``HydroGNSS-<sat>/<product folder>/yyyy-MM/dd/Hhh``."""
    if hour not in GRANULE_HOURS:
        raise ValueError(f"hour must be one of {GRANULE_HOURS}, got {hour}")
    if product not in PRODUCT_DIRS:
        raise ValueError(f"unknown product {product!r}; known: {list(PRODUCT_DIRS)}")
    return "/".join(
        [SAT_DIR.format(sat=sat), PRODUCT_DIRS[product], f"{day:%Y-%m}", f"{day:%d}", f"H{hour:02d}"]
    )


def l3_dir(product: str, day: date) -> str:
    """Remote folder of one L3 file: ``L3Products/<dir>/yyyy-MM/dd`` (FB: ``L3Products/FB/yyyy-MM``)."""
    if product not in L3_PRODUCT_DIRS:
        raise ValueError(f"unknown L3 product {product!r}; known: {list(L3_PRODUCT_DIRS)}")
    parts = [L3_DIR, L3_PRODUCT_DIRS[product], f"{day:%Y-%m}"]
    if product not in L3_MONTHLY:
        parts.append(f"{day:%d}")
    return "/".join(parts)


def month_dir(sat: int, product: str, year: int, month: int) -> str:
    """Folder of one month of a product on the server."""
    return "/".join([SAT_DIR.format(sat=sat), PRODUCT_DIRS[product], f"{year:04d}-{month:02d}"])
