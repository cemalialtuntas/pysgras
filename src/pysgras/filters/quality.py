"""Quality screening on the canonical table.

Presets are starting points. Thresholds used in a study must be reported in
the paper together with the product version (the L1b flag thresholds of each granule
are stored with it, see ``pysgras.io.read_granule_attrs``).

HydroGNSS notes (docs/reference/hydrognss/notes/05_quality_flags.md):
- In L1b 1.4.4.0, low_quality == very_low_snr OR rfi, so presets that list all three are
  redundant but explicit. low_agsp is not part of low_quality.
- inc_angle_max 65 deg is a PySGRAS choice; the L1b HighIncidenceAngle baseline is 50 deg
  (not present in the 2026 files) and the FT processor uses 35 deg.
- PowerSpreadRatio (``coherence``) and ``coherency`` are only meaningful with psr_bad clear.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from pysgras.missions.hydrognss import flags as hg_flags

__all__ = ["apply", "masks", "PRESETS", "QualityCriteria", "report"]


@dataclass
class QualityCriteria:
    """Quality criteria of the Level 1 point table.

    A point is rejected when one of the flags of ``exclude_flags`` is set (names of
    ``pysgras.missions.hydrognss.flags``), its SNR is below ``snr_min`` (dB), its incidence angle is
    above ``inc_angle_max`` (degrees), a column of ``require`` has no finite value, or a column of
    ``max_values`` is above its limit.
    """

    exclude_flags: tuple[str, ...] = ()
    snr_min: float | None = None
    inc_angle_max: float | None = None
    require: tuple[str, ...] = field(default_factory=tuple)  # columns that must be finite
    max_values: dict[str, float] = field(default_factory=dict)  # column -> upper limit (inclusive)


PRESETS: dict[str, QualityCriteria] = {
    "none": QualityCriteria(),
    # L1b observables (reflectivity, nbrcs).
    "default": QualityCriteria(
        exclude_flags=(
            "low_quality",
            "very_low_snr",
            "direct_signal_in_ddm",
            "rfi",
            "px_rfi",
            "px_correlator_anomaly",
        ),
        inc_angle_max=65.0,
        require=("reflectivity",),
    ),
    # Keeps low-SNR-driven flags out (the L1b RFI and overall-quality flags follow
    # low SNR closely in 2026-08 data). Removes direct-signal, low antenna gain, NOC RFI / CA.
    "lenient": QualityCriteria(
        exclude_flags=(
            "very_low_snr",
            "direct_signal_in_ddm",
            "low_agsp",
            "px_rfi",
            "px_correlator_anomaly",
        ),
        inc_angle_max=65.0,
        require=("reflectivity",),
    ),
    # NOC L1B-PX observables (reflectivity_px, nbrcs_px); PX is L1/E1 LHCP only at first.
    "px": QualityCriteria(
        exclude_flags=(
            "low_quality",
            "very_low_snr",
            "direct_signal_in_ddm",
            "rfi",
            "px_rfi",
            "px_correlator_anomaly",
            "px_qc_fail",
        ),
        inc_angle_max=65.0,
        require=("reflectivity_px",),
    ),
    # IEEC L1B-CX coherence (PowerSpreadRatio, Coherency): PSR window inside the DDM and the DDM
    # peak within 3 pixels of the nominal specular point (PM5 A.5.2).
    "coherence": QualityCriteria(
        exclude_flags=(
            "very_low_snr",
            "direct_signal_in_ddm",
            "px_rfi",
            "px_correlator_anomaly",
            "psr_bad",
        ),
        inc_angle_max=65.0,
        require=("coherence",),
        max_values={"psr_peak_offset": 3.0},
    ),
}
"""The Level 1 quality presets by name: ``none``, ``default``, ``lenient``, ``px`` and ``coherence``."""


def masks(df: pd.DataFrame, crit: QualityCriteria) -> dict[str, np.ndarray]:
    """One boolean 'rejected by this criterion' array per criterion."""
    out: dict[str, np.ndarray] = {}
    q = df["qflags"].to_numpy(dtype=np.uint64)
    for name in crit.exclude_flags:
        out[f"flag:{name}"] = hg_flags.any_set(q, [name])
    if crit.snr_min is not None:
        out["snr_min"] = ~(df["snr"].to_numpy() >= crit.snr_min)
    if crit.inc_angle_max is not None:
        out["inc_angle_max"] = df["inc_angle"].to_numpy() > crit.inc_angle_max
    for col in crit.require:
        out[f"finite:{col}"] = ~np.isfinite(df[col].to_numpy(dtype="float64"))
    for col, vmax in crit.max_values.items():
        if col not in df.columns:
            warnings.warn(f"column {col!r} not in table (extracted with an older varmap?); "
                          f"criterion max:{col} skipped", stacklevel=3)
            continue
        out[f"max:{col}"] = ~(df[col].to_numpy(dtype="float64") <= vmax)
    return out


def apply(df: pd.DataFrame, preset: str | QualityCriteria = "default") -> pd.DataFrame:
    """Points that pass the criteria; ``preset`` is a name of ``PRESETS`` or a ``QualityCriteria``."""
    crit = PRESETS[preset] if isinstance(preset, str) else preset
    rej = np.zeros(len(df), dtype=bool)
    for m in masks(df, crit).values():
        rej |= m
    return df.loc[~rej].reset_index(drop=True)


def report(df: pd.DataFrame, preset: str | QualityCriteria = "default") -> pd.DataFrame:
    """Rejection fraction per criterion (overlapping) and in total."""
    crit = PRESETS[preset] if isinstance(preset, str) else preset
    ms = masks(df, crit)
    n = max(len(df), 1)
    rows = [(k, int(v.sum()), v.sum() / n) for k, v in ms.items()]
    total = np.zeros(len(df), dtype=bool)
    for v in ms.values():
        total |= v
    rows.append(("total", int(total.sum()), total.sum() / n))
    return pd.DataFrame(rows, columns=["criterion", "n_rejected", "fraction"])
