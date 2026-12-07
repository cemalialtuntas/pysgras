"""Canonical quality-flag bits for HydroGNSS L1 (metadata_L1_merged).

The reader packs native flags into the ``qflags`` bit mask in this fixed bit
order. Native variables per bit are defined in the varmap YAML.

Native sources (L1 merged, ``Channel<N>/Incoherent``):
  L1b (SSTL): LowOverallQuality, LowSNR, VeryLowSNR, DirectSignalInDDM,
              HighNoiseKurtosis, LowAGSP, RFInterferenceFlag, SystemGainSourceFlagNadir
  L1B-PX (NOC): RFI_flag, CA_flag, SI_flag, QC_pass_flag (L1/E1 LHCP only)
  L1B-CX (IEEC): PSRQualityFlags (1 = bad)

Notes from the documents and data (docs/reference/hydrognss/notes/05_quality_flags.md):
- L1b thresholds are root attributes of each file (L1b 1.4.4.0: LowSNR 0.5 dB,
  VeryLowSNR -5 dB, LowAGSP 0 dB); the ATBD baseline values differ.
- LowOverallQuality equals VeryLowSNR OR RFInterferenceFlag in L1b 1.4.4.0 data
  (documents: VeryLowSNR OR LowAGSP OR TBD).
- RFInterferenceFlag is not documented and follows low SNR; use px_rfi for RFI.
- QC_pass_flag: data show 1 = pass; 0 = CA/RFI or not calibrated. PM5 A.5.1 text
  states the opposite. Recheck on new L1B-PX versions.
- PSRQualityFlags (documented as DDMPeakQualityFlags): 1 = bad. PowerSpreadRatio is
  not set to 0 for bad rows, so mask it with psr_bad.
"""

from __future__ import annotations

import numpy as np

__all__ = ["any_set", "BIT", "decode", "DESCRIPTIVE", "FLAG_BITS", "mask_of"]

# Bit order is part of the stored data format: append new flags, never reorder.
FLAG_BITS: tuple[str, ...] = (
    "low_quality",            # L1b LowOverallQuality
    "low_snr",                # L1b LowSNR
    "very_low_snr",           # L1b VeryLowSNR
    "direct_signal_in_ddm",   # L1b DirectSignalInDDM
    "high_noise_kurtosis",    # L1b HighNoiseKurtosis
    "low_agsp",               # L1b LowAGSP
    "rfi",                    # L1b RFInterferenceFlag
    "px_rfi",                 # NOC RFI_flag
    "px_correlator_anomaly",  # NOC CA_flag
    "px_sea_ice",             # NOC SI_flag (surface description, not a defect)
    "px_qc_fail",             # NOC QC_pass_flag == 0
    "psr_bad",                # IEEC PSRQualityFlags == 1
    "gain_estimate",          # L1b SystemGainSourceFlagNadir == 1 (no blackbody / external gain)
)
"""Flag names in bit order of the ``qflags`` column (bit 0 first)."""

BIT = {name: i for i, name in enumerate(FLAG_BITS)}
"""Bit number of each flag name."""

# Flags that describe the surface rather than a defect; not removed by default.
DESCRIPTIVE = ("px_sea_ice",)
"""Flags that describe the surface rather than a defect; the presets do not remove them."""


def mask_of(names) -> np.uint64:
    """Bit mask of the named flags, for use with the ``qflags`` column."""
    m = 0
    for n in names:
        m |= 1 << BIT[n]
    return np.uint64(m)


def any_set(qflags, names) -> np.ndarray:
    """True where at least one of the named flags is set in ``qflags``."""
    return (np.asarray(qflags, dtype=np.uint64) & mask_of(names)) != 0


def decode(qflags) -> dict[str, np.ndarray]:
    """One boolean array per flag name of ``FLAG_BITS`` from the ``qflags`` column."""
    q = np.asarray(qflags, dtype=np.uint64)
    return {n: (q & np.uint64(1 << i)) != 0 for i, n in enumerate(FLAG_BITS)}
