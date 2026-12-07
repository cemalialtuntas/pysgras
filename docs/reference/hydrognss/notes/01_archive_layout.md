# 01 Archive layout, file names, time reference

Sources: PM5 sections 3.3, 7, 9.1, A.1.1, A.3 to A.8.

## Top level (PM5 7, Table 7-2, p.35)

- `HydroGNSS-1/`, `HydroGNSS-2/`: L1 and L2 per satellite.
- `L3Products/`: L3 merged from both satellites.
- FILE: the server folder is `L1A_L1B` (underscore). PM5 Table 7-3 writes `L1A-L1B`,
  while PM5 A.3.x file paths write `/L1A_L1B/`. Code uses `L1A_L1B`.
- Section 7 text writes `HydroGNSS1` without hyphen; tables and server use `HydroGNSS-1`.

## 6 h segmentation (PM5 7.1, Table 7-1, p.33)

- Folder `yyyy-MM/dd/Hhh`, hh in {00, 06, 12, 18}, label = centre of collection.
- Coverage is centre minus 3 h to centre plus 3 h, end excluded.
  Example: `2025-06/30/H00` covers 2025-06-29 21:00 to 2025-06-30 03:00 (previous day evening).
- FILE: `FirstTimeStamp = 2026-08-01T03:00:00.996`, `LastTimeStamp = 08:59:59.996` for H06.
- File attribute `FileIDCode` holds the segment id (FILE uses backslashes: `2026-08\01\H06`).

## Files per segment (PM5 Table 7-3 p.35, Table 3-2 p.17)

| Folder | Files |
|---|---|
| `L1A_L1B/yyyy-MM/dd/Hhh/` | `metadata_L1_merged.nc`, `DDMs.nc`, `CoherentMeasurements.nc`, `directSignalPowerL1E1.nc`, `directSignalPowerL5E5.nc`, `blackbodyNadirL1E1LHCP.nc`, `blackbodyNadirL1E1RHCP.nc`, `blackbodyNadirL5E5LHCP.nc`, `blackbodyNadirL5E5RHCP.nc`, `blackbodyZenithL1E1.nc`, `blackbodyZenithL5E5.nc` |
| `L2OP-SSM/<seg>/` | `L2OP-SSM.nc` |
| `L2OP-FT/<seg>/` | `L2FT.nc` |
| `L2OP-SI/<seg>/` | `L2OP_SI.nc` (section 3.3 writes `L2OP-SI.nc`) |
| `L2OP-FB/<seg>/` | `L2OP-FB.nc` |
| `L2OP-SWS/<seg>/` | `L2OP_SWS.nc` (section 3.3 writes `L2OP-SWS.nc`) |
| `L3Products/FB/yyyy-MM_yyyy-MM/` | `L3OP-FB.nc` |
| `L3Products/FT/yyyy-MM/dd/` | `L3OP-FT.nc` (A.8.2 example name `L3FT20180818.nc`) |
| `L3Products/L3OP-SSM/yyyy-MM/dd/` | `L3OP-SSM.nc` |

- Only the final merged L1 metadata is published; `metadata_L1a.nc`, `metadata_L1b.nc`,
  `L1B_PX.nc`, `L1B_CX.nc`, `L1B_CC.nc` are internal (PM5 9.3, p.46).
- The zenith blackbody name is written both `blackbodyZenithL1E1.nc` and
  `blackbodyZenithE1L1.nc` in PM5 9.1. Trust the server listing.
- L2/L3 file names are fixed (no date in the name), so the folder path identifies the product.
- FILE: L2 folders not checked on the server yet. L3 root `L3Products/` confirmed.

## Time (PM5 A.1.1 p.53, A.3.1.3 p.59)

- Receiver time is GPS week and seconds, converted to UTC with the GPS-UTC offset
  (attribute `GpsUTCOffset`, FILE = 18 s).
- Stored times are MATLAB datenum: days since 0000-01-00 (`IntegrationMidPointTime`).
  Ground processing uses .NET DateTime ticks (100 ns), so precision is 100 ns.
- `IntegrationStartTime`, `IntegrationEndTime`: int64 .NET ticks since 0001-01-01 00:00 UTC
  (PM5 A.3.1.3). Not used by PySGRAS.
- `IntegrationMidPointTime` is the DDM epoch (mid-point of the 1 s integration) and the key
  linking root, track, channel and incoherent arrays.
- Coherent channel samples are 250 Hz and not synchronised with DDM time stamps (PM5 9.1 p.41).
- Confirmed 2026-11-25: datenum is UTC (time check of real files, `pysgras timecheck`).

## Product levels (PM5 3.4, p.17-18)

- L0a raw IF (bursts only), L0b on-board DDMs.
- L1a: DDMs, coherent data, collated metadata (deterministic).
- L1b: derived corrections, calibration, quality flags (model dependent).
- L1b_ext: NOC PX (ocean a posteriori calibration, QC flags), IEEC CX (PSR) and CC (coherence).
- L1Merged: L1a + L1b + L1b_ext in one file.
- L2: track-wise geophysical products. L3: gridded, both satellites, time averaged.

## Mission facts used in analyses (PM5 3.1 p.15, 3.6; MRD3)

- Two satellites, sun-synchronous, 10:30 LTAN, target altitude 550 km (injection 510 km),
  phased 180 deg.
- Target resolution 25 km (threshold), 1 km goal for coherent reflections.
  Temporal resolution 15 days over 80 % of the globe for two satellites (PM5 3.2).
