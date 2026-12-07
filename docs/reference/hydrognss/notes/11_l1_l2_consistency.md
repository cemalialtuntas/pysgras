# 11 L1 vs L2 consistency (2026-11-30)

Generated with `tools/l1_l2_consistency.py` on two local granules (no server access). L1: the local
`metadata_L1_merged.nc` read with the PySGRAS L1 reader. L2: the five L2 files of the same granule, read
with `read_l2`. Join: `pysgras.analysis.join.join_l2` on satellite, granule, track id and time.

| Granule | L1Merge on the server (local file) | L1Merge cited in the L2 files |
|---|---|---|
| HG1 2026-08-01 H06 | 1.4.4.1 | 1.4.4.1 (all five products) |
| HG1 2026-06-15 H06 | 1.4.3.2 | 1.4.3.0 (SSM, FT, SI), 1.4.3.2 (SWS), FB attribute wrong (2.1.7.2) |

## Results

1. Rows and positions. Every L2 row of the five products has an L1 epoch with the same track id and
   time, at the same position (distance 0 km), in both granules. FT, SI, FB and SWS have one row per L1
   epoch (73393 and 80835 rows); SSM has one row per epoch of the tracks it keeps (73137 of 73393 in
   2026-08-01, all 80835 in 2026-06-15). A time tolerance of 0.5 s adds no match.
2. Version behind the L2. The L2 of 2026-06-15 cites L1Merge 1.4.3.0, while the L1 on the server is
   1.4.3.2. Rows, positions, the L1b flags and the PSR peak offset are still identical, so the two L1
   processings agree in these quantities for this granule.
3. L2 FT flags. `LowOverallQuality`, `LowSNR`, `VeryLowSNR` and `LowAGSP` of L2 FT equal the L1b flags of
   channel 0 (L1/E1 LHCP) on 100 % of the rows; the `...ChannelL5E5` flags equal channel 2 (L5/E5 LHCP)
   on 100 %. FT uses the LHCP channels only.
4. L2 SI (1 Hz). `DDMPeakOffsetDistance` equals the L1 `psr_peak_offset` of channel 0 on 100 % of the rows.
   `SIOverallQualityFlags` (4.0.1.0) is not the L1 PSR quality flag (78 % agreement with channel 0); it
   is a flag of its own. In 3.1.7.0 it is empty.
5. L2 SI (25 Hz). The `High_Resolution` table equals the L1 coherent samples of channel 0 (L1/E1 LHCP)
   sample by sample: 1791208 of 1791208 (2026-08-01) and 2144253 of 2144253 (2026-06-15, after the
   reader drops the invalid 3.1.7.0 positions). Other channels match only where their samples share the
   channel 0 time stamps.
6. L2 SWS. `SI` (sea ice) equals the NOC PX `SI_flag` of channel 0 on 100 % of the rows with a value.
   `QC_pass_flag` is stricter than the PX QC flag in L1: every SWS QC-passed row is PX-passed, but only
   4.65 % of the PX-passed rows pass the SWS QC (2026-08-01); none of them is over land. In 2026-06-15 no
   row passes the SWS QC.
7. L2 SSM reflectivity. The cell value `Reflectivity_LHCP_dB` is the mean of the linear L1b reflectivity
   (`ReflectionCoefficientAtSP`) of the L1 LHCP points of the same track in the same EASE-Grid 2.0 25 km
   cell that have `LowSNR` = 0, converted to dB: 99.54 % (2026-08-01) and 99.44 % (2026-06-15) of the cells
   agree within 0.01 dB, and `NumIntegratedSPs_LHCP` equals the number of these points. Without the
   LowSNR selection only 61 to 65 % of the cells agree; with LowOverallQuality = 0 or VeryLowSNR = 0
   65 to 70 %. The remaining 0.5 % of the cells are not explained yet (cells shared with a neighbouring
   granule are a candidate).
8. L2 FB has no L1 counterpart variable; rows and positions match as in point 1.

## Consequences for PySGRAS

- L2 rows can be joined to L1 points with equal times (no tolerance) for both checked processor
  versions; `join_l2` and `pysgras join` do this.
- The L2 FT flags and the L2 SI peak offset add no information to L1; the L2 tables keep them for
  convenience and for files used without L1.
- The SSM reflectivity can be reproduced from L1 points (LowSNR = 0, LHCP, cell mean of linear values).
  This is the basis for an L1-based soil-moisture comparison in the case study.
- SWS QC is an ocean wind QC on top of the PX QC; SWS sea ice is the PX sea-ice flag.

## Tables

The tables below are the script output for both granules.

### HG1_20260801_H06 (L1Merge on the server 1.4.4.1; L1 rows 262306)

#### Matching rows (track id and time)

| product | version | l1_behind | l2_rows | l1_epochs | matched_exact | dist_km_median | dist_km_max | matched_0.5s |
|---|---|---|---|---|---|---|---|---|
| SSM | 3.6 | 1.4.4.1 | 73137 | 73393 | 73137 | 0 | 0 | 73137 |
| FT | v6.1.2 | 1.4.4.1 | 73393 | 73393 | 73393 | 0 | 0 | 73393 |
| SI | 4.0.1.0 | 1.4.4.1 | 73393 | 73393 | 73393 | 0 | 0 | 73393 |
| FB | v.2.0 | 1.4.4.1 | 73393 | 73393 | 73393 | 0 | 0 | 73393 |
| SWS | OP Beta Release 9 - v0.39 | 1.4.4.1 | 73393 | 73393 | 73393 | 0 | 0 | 73393 |


#### L2 FT flags vs L1b flags in L1 qflags (agreement per L1 channel)

| l2 column | l1 | ch0 L1 LHCP | ch1 L1 RHCP | ch2 L5 LHCP | ch3 L5 RHCP | l2 true % |
|---|---|---|---|---|---|---|
| low_quality | low_quality | 100.00 | 52.52 | 84.82 | 49.39 | 41.21 |
| low_snr | low_snr | 100.00 | 77.32 | 91.88 | 75.57 | 73.18 |
| very_low_snr | very_low_snr | 100.00 | 51.96 | 84.97 | 46.99 | 38.66 |
| low_agsp | low_agsp | 100.00 | 96.01 | 74.11 | 74.11 | 33.54 |
| low_quality_l5 | low_quality | 84.82 | 55.20 | 100.00 | 55.76 | 46.84 |
| low_snr_l5 | low_snr | 91.88 | 80.07 | 100.00 | 79.25 | 76.29 |
| very_low_snr_l5 | very_low_snr | 84.97 | 53.14 | 100.00 | 53.34 | 44.36 |
| low_agsp_l5 | low_agsp | 74.11 | 76.22 | 100.00 | 100.00 | 14.84 |


#### L2 SI (1 Hz) PSR peak offset vs L1 psr_peak_offset, quality vs L1 psr_bad

| l2 column | l1 | ch0 L1 LHCP | ch1 L1 RHCP | ch2 L5 LHCP | ch3 L5 RHCP |
|---|---|---|---|---|---|
| psr_peak_offset | psr_peak_offset | 100.00 | 33.80 | 24.14 | 9.28 |
| si_bad | psr_bad | 77.94 | 59.19 | 76.80 | 56.15 |


#### L2 SWS QC and sea ice vs NOC PX flags in L1 (px_qc_fail, px_sea_ice)

| l2 column | l1 | ch0 L1 LHCP | ch1 L1 RHCP | ch2 L5 LHCP | ch3 L5 RHCP | l2 true % |
|---|---|---|---|---|---|---|
| qc_pass | not px_qc_fail | 29.73 | 3.42 | 2.69 | 2.69 | 3.42 |
| sea_ice | px_sea_ice | 100.00 | 79.16 | 84.83 | 84.83 | 20.84 |


SWS QC vs NOC PX QC of L1 LHCP:

| rows | sws_qc_pass_pct | l1_px_pass_pct | px_pass_given_sws_pass_pct | sws_pass_given_px_pass_pct | sws_pass_over_land_pct |
|---|---|---|---|---|---|
| 73137 | 3.42 | 73.69 | 100.00 | 4.65 | 0.00 |


#### L2 SSM cell reflectivity vs L1b reflectivity of the L1 LHCP points in the cell

SSM cells with reflectivity (track, EASE-Grid 2.0 25 km cell): 1294; cells with a single value in all their rows: 100.00 %


| L1 points used | cells | diff_db_median | abs_diff_lt_0.01_pct | abs_diff_lt_0.5_pct | corr | n_equal_pct |
|---|---|---|---|---|---|---|
| all | 1294 | -0 | 61.13 | 62.21 | 0.977 | 61.13 |
| LowOverallQuality=0 | 1290 | -0 | 65.74 | 66.98 | 0.9865 | 66.05 |
| VeryLowSNR=0 | 1294 | -0 | 65.53 | 66.62 | 0.9867 | 65.53 |
| LowSNR=0 | 1294 | 0 | 99.54 | 99.77 | 0.9996 | 99.54 |


#### L2 SI 25 Hz table vs L1 coherent channel samples (exact track id and time)

| cc_channel | cc_rows | si_high_rows | matched | si_rows_matched_pct | dist_km_max |
|---|---|---|---|---|---|
| 0 | 1791208 | 1791208 | 1791208 | 100.00 | 0 |
| 1 | 1793356 | 1791208 | 1777664 | 99.24 | 0 |
| 2 | 1419597 | 1791208 | 1400681 | 78.20 | 0 |
| 3 | 1419604 | 1791208 | 1400790 | 78.20 | 0 |


(read and compared in 73 s)

### HG1_20260615_H06 (L1Merge on the server 1.4.3.2; L1 rows 286926)

#### Matching rows (track id and time)

| product | version | l1_behind | l2_rows | l1_epochs | matched_exact | dist_km_median | dist_km_max | matched_0.5s |
|---|---|---|---|---|---|---|---|---|
| SSM | 3.6 | 1.4.3.0 | 80835 | 80835 | 80835 | 0 | 0 | 80835 |
| FT | v6.1.2 | 1.4.3.0 | 80835 | 80835 | 80835 | 0 | 0 | 80835 |
| SI | 3.1.7.0 | 1.4.3.0 | 80835 | 80835 | 80835 | 0 | 0 | 80835 |
| FB | v.1.6 | 2.1.7.2 | 80835 | 80835 | 80835 | 0 | 0 | 80835 |
| SWS | OP Beta Release 9 - v0.39 | 1.4.3.2 | 80835 | 80835 | 80835 | 0 | 0 | 80835 |


#### L2 FT flags vs L1b flags in L1 qflags (agreement per L1 channel)

| l2 column | l1 | ch0 L1 LHCP | ch1 L1 RHCP | ch2 L5 LHCP | ch3 L5 RHCP | l2 true % |
|---|---|---|---|---|---|---|
| low_quality | low_quality | 100.00 | 57.60 | 82.65 | 53.65 | 47.90 |
| low_snr | low_snr | 100.00 | 80.78 | 90.52 | 79.23 | 77.89 |
| very_low_snr | very_low_snr | 100.00 | 57.38 | 81.78 | 49.71 | 42.81 |
| low_agsp | low_agsp | 100.00 | 96.89 | 73.33 | 73.00 | 42.63 |
| low_quality_l5 | low_quality | 82.65 | 57.38 | 100.00 | 56.10 | 48.50 |
| low_snr_l5 | low_snr | 90.52 | 79.29 | 100.00 | 79.77 | 78.04 |
| very_low_snr_l5 | very_low_snr | 81.78 | 54.83 | 100.00 | 53.70 | 46.03 |
| low_agsp_l5 | low_agsp | 73.33 | 75.21 | 100.00 | 96.76 | 14.78 |


#### L2 SI (1 Hz) PSR peak offset vs L1 psr_peak_offset, quality vs L1 psr_bad

| l2 column | l1 | ch0 L1 LHCP | ch1 L1 RHCP | ch2 L5 LHCP | ch3 L5 RHCP |
|---|---|---|---|---|---|
| psr_peak_offset | psr_peak_offset | 100.00 | 34.47 | 21.51 | 9.59 |
| si_bad | psr_bad |  |  |  |  |


#### L2 SWS QC and sea ice vs NOC PX flags in L1 (px_qc_fail, px_sea_ice)

| l2 column | l1 | ch0 L1 LHCP | ch1 L1 RHCP | ch2 L5 LHCP | ch3 L5 RHCP | l2 true % |
|---|---|---|---|---|---|---|
| qc_pass | not px_qc_fail | 29.77 | 0.00 | 0.00 | 0.00 | 0.00 |
| sea_ice | px_sea_ice | 100.00 | 86.29 | 84.55 | 84.55 | 13.71 |


SWS QC vs NOC PX QC of L1 LHCP:

| rows | sws_qc_pass_pct | l1_px_pass_pct | px_pass_given_sws_pass_pct | sws_pass_given_px_pass_pct | sws_pass_over_land_pct |
|---|---|---|---|---|---|
| 80835 | 0.00 | 70.23 |  | 0.00 |  |


#### L2 SSM cell reflectivity vs L1b reflectivity of the L1 LHCP points in the cell

SSM cells with reflectivity (track, EASE-Grid 2.0 25 km cell): 1419; cells with a single value in all their rows: 100.00 %


| L1 points used | cells | diff_db_median | abs_diff_lt_0.01_pct | abs_diff_lt_0.5_pct | corr | n_equal_pct |
|---|---|---|---|---|---|---|
| all | 1419 | -0 | 65.19 | 66.95 | 0.9748 | 65.19 |
| LowOverallQuality=0 | 1413 | -0 | 69.71 | 71.83 | 0.9877 | 70.13 |
| VeryLowSNR=0 | 1419 | -0 | 69.84 | 71.60 | 0.987 | 69.84 |
| LowSNR=0 | 1419 | 0 | 99.44 | 99.58 | 0.9999 | 99.44 |


#### L2 SI 25 Hz table vs L1 coherent channel samples (exact track id and time)

| cc_channel | cc_rows | si_high_rows | matched | si_rows_matched_pct | dist_km_max |
|---|---|---|---|---|---|
| 0 | 2167531 | 2144253 | 2144253 | 100.00 | 0 |
| 1 | 2167564 | 2144253 | 1713200 | 79.90 | 5.302e-05 |
| 2 | 1626970 | 2144253 | 844646 | 39.39 | 5.438e-05 |
| 3 | 1627001 | 2144253 | 840989 | 39.22 | 0.0009313 |


(read and compared in 72 s)
