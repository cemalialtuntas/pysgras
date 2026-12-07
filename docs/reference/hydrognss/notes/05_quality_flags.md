# 05 Quality flags

Sources: PM5 9.2.1, A.4.2, A.4.3.3.3.1 (p.87-88), A.5.1 (p.89-90), A.5.2, A.5.3;
L1ATBD12 3.2.8; PXATBD3 3.3.7, 3.4; IEECATBD47 4.1.2, 4.2.2; FTATBD31 2.1.1; FILE; DATA.
Machine-readable: `../yaml/flags.yaml`. All flags: 0 = not set, 1 = set, unless stated.

## L1b core (SSTL), `Channel<FE>/Incoherent`, uint8

| Flag | Meaning | Doc threshold (L1ATBD12) | FILE threshold attribute |
|---|---|---|---|
| `LowSNR` | SNR below threshold | -2 dB | `LowSNRThreshold` 0.5 |
| `VeryLowSNR` | SNR below lower threshold | -8 dB | `VeryLowSNRThreshold` -5.0 |
| `LowAGSP` | antenna gain to SP below threshold | 5 dBi | `LowAGSPThreshold` 0.0 |
| `HighNoiseKurtosis` | noise-box excess kurtosis above threshold (RFI hint) | not given | `HighNoiseKurtosisThreshold` 4.0 |
| `DirectSignalInDDM` | direct signal delay and Doppler inside the DDM window (geometry only, 1 chip and 1000 Hz guard) | | |
| `HighIncidenceAngle` | incidence above threshold (track level) | 50 deg | FILE: variable and threshold absent |
| `LowOverallQuality` | summary, see below | | |
| `RFInterferenceFlag` | not documented in PM5 or L1ATBD12 | | |

- DATA confirms the FILE thresholds: LowSNR switches exactly at 0.5 dB, VeryLowSNR at -5 dB,
  LowAGSP at 0 dB. Always read thresholds from the root attributes of each file.
- `LowOverallQuality` documented as bitwise OR of VeryLowSNR, LowAGSP and other TBD flags
  (PM5 p.88, L1ATBD12 3.2.8.8); also raised when the system gain is a fixed estimate (PM5 p.86).
  DATA (L1b 1.4.4.0, 9926 rows, all signals): LowOverallQuality == VeryLowSNR OR
  RFInterferenceFlag with zero exceptions. LowAGSP is not included (291 rows with LowAGSP set
  and LowOverallQuality clear).
- `RFInterferenceFlag` (FILE only): set on 67 % (L1 LHCP) to 97 % (L5 RHCP) of DATA rows,
  includes rows with SNR up to 2.5 dB and VeryLowSNR clear (350 rows). Behaves as a noise or
  low-signal indicator, not as an RFI map (one week of Iberia data, August 2026). L1ATBD12 5.2 lists RFI
  detection as future work.
- `SystemGainSourceFlagNadir` 1 = gain estimate used (no blackbody or external reference).

## NOC L1B-PX, `Channel<FE>/Incoherent`, int8

| Flag | Doc meaning | Note |
|---|---|---|
| `RFI_flag` | GFRI: multiple Doppler "bands" of correlated power across delays; 1 = RFI | all surfaces |
| `CA_flag` | TCAD: single high-power band at one delay across Dopplers; 1 = correlator anomaly | all surfaces |
| `SI_flag` | GSID sea ice; 1 = ice; only |lat| > 45 deg, ocean, > 25 km from coast; else 0 | surface descriptor |
| `QC_pass_flag` | PM5 A.5.1: 0 if CA and RFI both 0, 1 if either is 1 | polarity conflict, below |

- PX processes L1/E1 LHCP only (PM5 9.2.2, PXATBD3 3.1). Other channels carry fill values.
- `Sigma0_CM2`, `ReflectionCoefficientAtSP_CM2`, `TEC`, `REC` are NaN when CA or RFI is set
  or the SP is over land (PM5 A.5.1). This explains PX NaN over land in our data.
- `QC_pass_flag` polarity. DATA (L1 LHCP, 2898 rows): every row with RFI_flag or CA_flag set
  has QC_pass_flag = 0; Galileo rows without RFI/CA have QC_pass_flag = 1; 65 % of GPS rows
  without RFI/CA also have 0, and all rows with finite `reflectivity_px` have 1.
  So in Beta R9 v0.39 the flag means 1 = pass, 0 = fail or not calibrated (e.g. GPS SVN
  without TEC entry). PM5 text states the opposite. PySGRAS follows the data (`px_qc_fail` =
  QC_pass_flag == 0). Recheck on each PX version.
- FTATBD31 Table 1 names the NOC flags `RFIFlag` and `CFFlag`; FILE names are `RFI_flag`,
  `CA_flag`.

## IEEC L1B-CX (power DDM), `Channel<FE>/Incoherent`

- `PowerSpreadRatio` float32; `Coherency` int16: -1 unknown, 0 incoherent, 1 coherent
  (PSR >= 2).
- `DDMPeakQualityFlags` (PM5, IEECATBD47) is stored as `PSRQualityFlags` (FILE), uint16,
  attribute "1:Bad,0:Good". IEECATBD47 4.1.2 agrees (1 = PSR window outside the DDM).
  PM5 A.5.2 states the opposite (0 = not computed). Follow FILE.
- Docs say PSR is set to 0 when the window is incomplete. DATA: PSR is never 0
  (range 0.05 to 32.4) while PSRQualityFlags = 1 on 54 % of rows, so PSR is still filled for
  "bad" rows in CX 2.1.5.4. Mask PSR with the flag; do not rely on PSR == 0.
- With 20 Doppler bins of 125 Hz the documented +/-2500 Hz window can never fit, which may
  explain the high bad share; to check with IEEC.
- `DDMPeakOffsetDistance` uint16 pixels: > 3 caution, > 13 PSR not representative of the SP.

## IEEC L1B-CC (coherent channel), `Channel<FE>/Coherent`

- `WF_CoherenceFlag` int16: 1 if `CoherenceCoefficient` >= 0.6 (25 Hz).
- `PercentageCoherenceCoefficient` (1 Hz): share of 40 ms samples with CC above 0.6.

## Other flags

- `StarTrackerBlindingFlag` (root): PM5 says 1 = blinded; FILE attribute says
  "0 if blinded, 1 otherwise". Follow FILE.
- `ModifiedYawSteeringFlag` (direct signal file): PM5 1 = modified (non-nominal);
  L1ATBD12 3.2.8.7 0 = modified, 1 = nominal, and its condition text is inverted relative to
  3.2.3.3.2. Not used by PySGRAS; verify before use.
- `InEclipse` 0 sunlit, 1 eclipse; `PositionFixValidity` 0 none, 1 2D, 2 3D;
  `ReceiverPositionSource` 0 predicted, 1 measured.

## How L2 processors use the flags

- FT (FTATBD31 2.1.1.1, 2.2.3.1): L1b flags copied to L2; L3 drops rows with
  `LowOverallQuality` by default (configurable VeryLowSNR, LowSNR, LowAGSP); incidence < 35 deg.
- SI (IEECATBD47 5.2): flags passed through, not applied; `SIOverallQualityFlags` = OR of
  LowOverallQuality, DDMPeakQualityFlags, DDMPeakOffsetDistance criterion.
- SWS (SWSATBD21): no output if CA, RFI or sea ice; SNR > 2.2 dB; > 25 km from coast.
- SSM (SSMATBD29 3.8): modal L1B flag per cell plus own 32-bit `SSMQuality`.
