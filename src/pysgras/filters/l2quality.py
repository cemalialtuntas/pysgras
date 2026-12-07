"""Quality presets for the L2 product tables (``read_l2``, ``pysgras extract --product``).

L2 tables carry their flags as named columns (booleans, labels, counts), so the criteria name columns:
``require`` (value present), ``exclude_true`` (flag must not be True; missing keeps the row),
``require_true`` / ``require_false`` (flag must be True / False; missing rejects the row) and
``min_values`` / ``max_values`` (inclusive limits; missing rejects the row). When the column of a
criterion is absent (another processor version): an ``exclude_true`` criterion is skipped; any other
criterion cannot be checked and rejects every row (e.g. SI 3.1.x has no coherent quality flag). Both
cases give a warning and are listed by ``report_l2``.

Presets are starting points; a study reports the preset, its criteria and the product versions.
Basis for each preset: docs/reference/hydrognss/notes/09_discrepancies.md (A41, A45-A49, A56-A64) and
notes/11_l1_l2_consistency.md.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

__all__ = ["apply_l2", "DEFAULT_PRESET", "infer_table", "L2_PRESETS", "L2Criteria", "masks_l2", "presets",
           "report_l2", "ssm_cells"]


@dataclass
class L2Criteria:
    """Quality criteria of a Level 2 product table.

    A row is kept when it passes all of them: the columns of ``require`` hold a value; the flag columns
    of ``exclude_true`` are not set (a flag column that the table does not have is skipped with a
    warning); the columns of ``require_true`` are True and those of ``require_false`` False; the columns
    of ``min_values`` and ``max_values`` are within their limits (inclusive). ``note`` describes the
    preset.
    """

    require: tuple[str, ...] = ()
    exclude_true: tuple[str, ...] = ()
    require_true: tuple[str, ...] = ()
    require_false: tuple[str, ...] = ()
    min_values: dict[str, float] = field(default_factory=dict)
    max_values: dict[str, float] = field(default_factory=dict)
    note: str = ""


_SSM_BITS = (
    "q_std_l1_lhcp", "q_std_l1_rhcp", "q_std_l5_lhcp", "q_snr_l1_lhcp", "q_snr_l1_rhcp", "q_snr_l5_lhcp",
    "q_high_elevation", "q_high_slope", "q_peak_distance", "q_clip_min", "q_clip_max", "q_high_coherence",
)

L2_PRESETS: dict[str, dict[str, L2Criteria]] = {
    "l2_ssm": {
        "default": L2Criteria(
            require=("ssm",), exclude_true=_SSM_BITS + ("l1_low_quality", "aux_no_dynamic"),
            note="SSMQuality problem bits clear; retrieval with dynamic auxiliary data (bit 17 clear: "
                 "the SSM ATBD rates retrievals without them as lower quality); 3.7: cell mode of L1b "
                 "LowOverallQuality clear"),
        "strict": L2Criteria(
            require=("ssm",), exclude_true=_SSM_BITS + ("l1_low_quality", "aux_no_dynamic"),
            min_values={"n_sp_lhcp": 3},
            note="default plus at least 3 L1 LHCP points (LowSNR = 0) in the cell"),
        "lenient": L2Criteria(
            require=("ssm",), exclude_true=_SSM_BITS + ("l1_low_quality",),
            note="as default, but retrievals without dynamic auxiliary data (bit 17) are kept"),
    },
    "l2_ft": {
        "default": L2Criteria(require=("ft_state",), exclude_true=("low_quality", "low_agsp"),
                              note="L1/E1 state; FT flags are the L1b flags of the L1 LHCP channel"),
    },
    "l2_si_low": {
        "default": L2Criteria(require=("water_flag",), require_false=("si_bad",),
                              max_values={"psr_peak_offset": 3},
                              note="SI quality good and DDM peak within 3 pixels; 3.1.x has no good rows"),
    },
    "l2_si_high": {
        "default": L2Criteria(require=("water_flag",), require_false=("si_bad",),
                              note="coherent quality flag good (4.0.x); 3.1.x has no such flag: no row "
                                   "passes"),
    },
    "l2_fb": {
        "default": L2Criteria(require=("agb",), require_true=("agb_valid",),
                              note="AGB present with the good / valid quality code of the version"),
    },
    "l2_sws": {
        "wind": L2Criteria(require=("u10",), require_true=("qc_pass",), note="NOC wind speed, SWS QC passed"),
        "sea_ice": L2Criteria(require=("sea_ice",), require_true=("qc_pass",),
                              note="sea ice where the SWS QC passed (sea ice is also given where it fails)"),
    },
}
"""The quality presets of the Level 2 tables, by table and preset name."""
DEFAULT_PRESET = {"l2_sws": "wind"}
"""Preset used when none is given, for the tables whose first preset is not called ``default``."""


def infer_table(df: pd.DataFrame) -> str:
    """Table name from the columns of an L2 table."""
    c = set(df.columns)
    if "ssm_quality" in c or "ssm" in c:
        return "l2_ssm"
    if "ft_state" in c:
        return "l2_ft"
    if "water_flag" in c:
        return "l2_si_low" if "psr_peak_offset" in c else "l2_si_high"
    if "agb" in c:
        return "l2_fb"
    if "u10" in c:
        return "l2_sws"
    raise ValueError("not an L2 product table (no ssm, ft_state, water_flag, agb or u10 column)")


def presets(table: str) -> list[str]:
    """Names of the quality presets of a product table (``l2_ssm``, ``l2_ft``, ...)."""
    return list(L2_PRESETS[table])


def _crit(df: pd.DataFrame, preset, table: str | None) -> tuple[L2Criteria, str]:
    if isinstance(preset, L2Criteria):
        return preset, table or infer_table(df)
    t = table or infer_table(df)
    name = preset or "default"
    if name == "default" and "default" not in L2_PRESETS[t]:
        name = DEFAULT_PRESET[t]
    if name not in L2_PRESETS[t]:
        raise ValueError(f"{t} presets: {', '.join(L2_PRESETS[t])}; got {name!r}")
    return L2_PRESETS[t][name], t


def _bool(s: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """(value, missing) as own numpy arrays."""
    miss = np.array(s.isna(), dtype=bool)
    val = np.array(s.astype("boolean").fillna(False), dtype=bool)
    return val, miss


def masks_l2(df: pd.DataFrame, crit: L2Criteria) -> tuple[dict[str, np.ndarray], list[str]]:
    """('rejected by this criterion' arrays, skipped exclude_true criteria whose column is absent).

    Other criteria with an absent column reject every row (key ``absent:<criterion>``).
    """
    out: dict[str, np.ndarray] = {}
    skipped: list[str] = []
    every = np.ones(len(df), dtype=bool)
    for col in crit.require:
        if col not in df:
            out[f"absent:require:{col}"] = every
            continue
        out[f"require:{col}"] = np.array(df[col].isna(), dtype=bool)
    for col in crit.exclude_true:
        if col not in df:
            skipped.append(f"exclude_true:{col}")
            continue
        val, _ = _bool(df[col])
        out[f"exclude_true:{col}"] = val
    for col, want in [(c, True) for c in crit.require_true] + [(c, False) for c in crit.require_false]:
        key = f"require_{str(want).lower()}:{col}"
        if col not in df:
            out[f"absent:{key}"] = every
            continue
        val, miss = _bool(df[col])
        out[key] = miss | (val != want)
    for col, lim in crit.min_values.items():
        if col not in df:
            out[f"absent:min:{col}"] = every
            continue
        v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
        out[f"min:{col}"] = ~(v >= lim)
    for col, lim in crit.max_values.items():
        if col not in df:
            out[f"absent:max:{col}"] = every
            continue
        v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
        out[f"max:{col}"] = ~(v <= lim)
    return out, skipped


def apply_l2(df: pd.DataFrame, preset: str | L2Criteria | None = "default",
             table: str | None = None) -> pd.DataFrame:
    """Rows of an L2 table that pass a preset (``l2_sws``: 'wind' or 'sea_ice'; 'default' = 'wind')."""
    crit, t = _crit(df, preset, table)
    ms, skipped = masks_l2(df, crit)
    if skipped:
        warnings.warn(f"{t}: criteria skipped, column absent: {', '.join(skipped)}", stacklevel=2)
    absent = [k[len("absent:"):] for k in ms if k.startswith("absent:")]
    if absent:
        warnings.warn(f"{t}: column absent, criterion cannot be checked, every row rejected: "
                      f"{', '.join(absent)}", stacklevel=2)
    rej = np.zeros(len(df), dtype=bool)
    for m in ms.values():
        rej = rej | m
    return df.loc[~rej].reset_index(drop=True)


def report_l2(df: pd.DataFrame, preset: str | L2Criteria | None = "default",
              table: str | None = None) -> pd.DataFrame:
    """Rejected rows per criterion (overlapping), skipped criteria, and the total."""
    crit, _ = _crit(df, preset, table)
    ms, skipped = masks_l2(df, crit)
    n = max(len(df), 1)
    rows = [(k, int(v.sum()), v.sum() / n) for k, v in ms.items()]
    rows += [(f"skipped (absent) {k}", 0, 0.0) for k in skipped]
    total = np.zeros(len(df), dtype=bool)
    for v in ms.values():
        total = total | v
    rows.append(("total", int(total.sum()), total.sum() / n))
    return pd.DataFrame(rows, columns=["criterion", "n_rejected", "fraction"])


def ssm_cells(df: pd.DataFrame, grid: str = "ease2-25km") -> pd.DataFrame:
    """One row per (granule, track, EASE-Grid 2.0 cell) of an L2 SSM table.

    L2 SSM rows are 1 Hz specular points; soil moisture, reflectivity and counts are cell values repeated
    for every point of the cell (notes 09 A56). Keeps the first row of each cell (time and position of
    that point) and adds ``ease_row``, ``ease_col``, ``cell_lat``, ``cell_lon`` and ``n_rows``.
    """
    from pysgras.grid.ease2 import get_grid

    g = get_grid(grid)
    cell = g.cell_id(df["sp_lon"].to_numpy(dtype=float), df["sp_lat"].to_numpy(dtype=float))
    keys = (["granule_id"] if "granule_id" in df else []) + ["track_id"]
    tmp = df.assign(_cell=cell)
    grp = tmp.groupby(keys + ["_cell"], sort=False, observed=True)
    out = grp.head(1).copy()
    out["n_rows"] = grp["_cell"].transform("size").loc[out.index].to_numpy()
    row, col = g.rowcol(out["_cell"].to_numpy())
    out["ease_row"], out["ease_col"] = row.astype("int32"), col.astype("int32")
    lon, lat = g.cell_center(out["_cell"].to_numpy())
    out["cell_lat"], out["cell_lon"] = lat, lon
    return out.drop(columns="_cell").reset_index(drop=True)
