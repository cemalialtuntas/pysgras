# 10 L2 and L3 products on the server (inventory 2026-11-29)

Source: server listing of 2026-11-29 02:44-03:12 UTC+3 (inventory script), 5961 files.
Versions: root attributes of the first file per product, satellite and month. Variable-level
structure per version: see the structure check (M3 step 2) and `../yaml/l2_products.yaml`.

## Layout

| Level | Folder | File | Note |
|---|---|---|---|
| L2 | `HydroGNSS-<n>/L2OP-SSM/yyyy-MM/dd/Hhh/` | `L2OP-SSM.nc` | as PM5 |
| L2 | `HydroGNSS-<n>/L2OP-FT/yyyy-MM/dd/Hhh/` | `L2OP-FT.nc` | PM5 file name `L2FT.nc` |
| L2 | `HydroGNSS-<n>/L2OP-SI/yyyy-MM/dd/Hhh/` | `L2OP_SI.nc` | as PM5 |
| L2 | `HydroGNSS-<n>/L2OP-FB/yyyy-MM/dd/Hhh/` | `L2OP-FB.nc` | as PM5, no KMZ on the server |
| L2 | `HydroGNSS-<n>/L2OP-SWS/yyyy-MM/dd/Hhh/` | `L2OP_SWS.nc` | as PM5 |
| L3 | `L3Products/L3OP-SSM/yyyy-MM/dd/` | `L3OP-SSM.nc` | daily |
| L3 | `L3Products/FT/yyyy-MM/dd/` | `L3OP-FT.nc` | daily file; input window varies (3 to 10 days in the samples, A60) |
| L3 | `L3Products/FB/yyyy-MM/` | `L3OP-FB.nc` | monthly folder (PM5 `yyyy-MM_yyyy-MM`, 6 months) |

One file per granule folder. L2 granules use the same 6 h granule folders as L1 (`H00`..`H18`).
`L3Products/FB/2026-05/` also holds `L3OP-FB_Emanuele.nc` and `L3OP-FB_original.nc` (same size as
the main file, older dates): readers must select `L3OP-FB.nc` only. A few L2 granule folders are empty.

## Coverage and sizes

| Product | HG1 | HG2 | Median size per file |
|---|---|---|---|
| L2 SSM, FT, SI, FB | 2026-06-01 to 2026-11-27, 650 granules (FB, FT 649 and 650) | 2026-06-16 to 2026-11-15, 483 (FT 482) | SI 52.4, SSM 13.5, FB 7.7, FT 4.1 MB |
| L2 SWS | 2026-06-01 to 2026-11-27, 651 | 2026-06-01 to 2026-11-15, 527 | 6.8 MB |
| L3 SSM | 2026-05-31 to 2026-10-31, 138 daily files | (both satellites) | 6.2 MB |
| L3 FT | 2026-05-31 to 2026-10-31, 107 daily files (gaps in July and October) | (both satellites) | 3.1 MB |
| L3 FB | 2026-05 to 2026-10, one file per month | (both satellites) | 45 to 52 MB |

- Totals: L2 about 91 GB (SI 56 GB), L3 1.6 GB.
- Every L2 granule has an L1 granule with a metadata file in the track index (1179 granules).
  1131 granules have all five L2 products; 46 to 47 L1 granules have SWS only (mainly HG2 2026-06-01..15
  and the first HG1 days), one (HG1 2026-07-10 H06) has no SWS.
- L2 files are small compared with the L1 metadata file (about 500 MB), so a full download per
  granule is cheap except for SI. Opening a file in place costs 4 to 18 s (SI 23 to 29 s) because of
  the many track groups.

## Structure (first file per product)

- All L2 products use one group per track (`000000`, ...; 100 to 244 per granule), like the L1 merged
  metadata. There are no root variables. PM5 describes FT and SWS with flat dimensions (`FTTrack`,
  `DateTime`); in the files `FTTrack` and `DateTimeTrack` are variables inside each track group.
- SSM track groups: `ObservationMidPointTime`, `ObservationUTCMidPointTime`, `DataLatitude`,
  `DataLongitude`, `SoilMoisture`, `SoilMoistureMap`, `NumIntegratedSPs_LHCP/RHCP`, `Uncertainty`,
  `SSMQuality`, `Reflectivity_LHCP_dB/RHCP_dB`, `AboveGroundBiomass`, `DEM_elevation`, `DEM_slope`,
  `LandUseLandCover`, plus `NumberOfSpecularPoints`, `NumberOfColumns`, `NumberOfRows`, `StringLength`.
  `Signal` (PM5) is absent in L2.
- FT track groups: `FTTrack`, `IntegrationMidPointTime`, `SpecularPointLat/Lon`, `FreezeThawState`,
  L1b flags (`LowOverallQuality`, `LowAGSP`, `LowSNR`, `VeryLowSNR`); the `...ChannelL5E5`
  variables exist only in some tracks.
- SI track groups: subgroups `High_Resolution` and `Low_Resolution` only.
- FB track groups: `AGB`, `AGBsize`, `Accuracy_Flag`, `IntegrationMidPointTime`, `LandCover`,
  `OnBoardLatitudes/Longitudes` (PM5 `Onboard...`), `SpecularPointLatitudes/Longitudes`,
  `Quality_Flag`, `Uncertainty_Flag`. `AGBsize` and `Accuracy_Flag` are not in PM5.
- SWS track groups: `DateTimeTrack`, `IntegrationMidPointTime`, `QC_pass_flag`, `SpecularPointLat/Lon`,
  `U10`, `SI` and channel subgroups `Channel0..3` (not `Incoherent` as in PM5).
- L3 SSM: one group `000000` with `MeanObservationTime`, `MeanObservationUTCTime`, `DataMeanLatitude`,
  `DataMeanLongitude`, `SoilMoisture`, `SoilMoistureMap`, `NumIntegratedSPs_LHCP/RHCP`, `Uncertainty`,
  `QualityFlag` (3.6; in 3.7 also `SSMQuality`, see below), `Reflectivity_LHCP_dB/RHCP_dB`, `AboveGroundBiomass`,
  `DEM_elevation`, `DEM_slope`, `LandUseLandCover`, `Signal`, `NumberOfPoints/Columns/Rows`.
- L3 FT: flat file, `FreezeThawState`, `FreezeThawStateChannelL5E5`, `QualityFlag`,
  `QualityFlagChannelL5E5`, `crs`, `date`, `datestamp`, `dnum`, `dnumChannelL5E5`, `x`, `y`.
- L3 FB: groups `Coordinates` (`Latitudes`, `Longitudes`), `Flags` (`Accuracy_Flag`, `Quality_Flag`,
  `Uncertainty_Flag`), `L3` (`AGB`), root `LandCover` (2026-05; later files: group `Auxiliary`);
  dimension variables `size 1`, `size 2`.

## Processor versions (first file per month)

| Product | Version attribute | Versions seen |
|---|---|---|
| L2 SSM | `L2_ProcessorVersion` | 3.4 (HG1 2026-06), 3.6 (2026-06 HG2 to 2026-09), 3.7 (HG1 from 2026-09-12, HG2 from 2026-09-26; see the notes below) |
| L2 FT | `L2 FT ProcessorVersion` | v6.1.2, v6.2.0 (from 2026-10) |
| L2 SI | `L2OP_SI_ProcessorVersion`, `L2OP_SI_RFModelVersion` | 3.1.6.0 (HG2 2026-06), 3.1.7.0 (HG1 2026-06), 3.1.8.0 (2026-07); 4.0.1.0 with RF model 4.0 (from 2026-08; earlier RF model 2.0) |
| L2 FB | `L2_ProcessorVersion` | v.1.6, v.2.0 (from 2026-08), v.2.1 (from 2026-10) |
| L2 SWS | `L2_ProcessorVersion` | always `OP Beta Release 9 - v0.39` (the L1B-PX version string) |
| L3 SSM | `L3_ProcessorVersion` | 3.6, 3.7 (from 2026-10) |
| L3 FT | `L3 ProcessorVersion` | v6.1.2.1, v6.2.0 (from 2026-08) |
| L3 FB | `L3_ProcessorVersion` | L3_OP_v.1.6, L3_OP_v.2.0 (2026-07, 2026-08), L3_OP_v.2.1 (from 2026-09) |

Notes on the version attributes:
- Naming differs between producers: underscores (SSM, SI, SWS), spaces (FT: `L1Merge ProcessorVersion`),
  and `L1a_Processor_version` / `L1b_Processor_version` (FB). Version lookup must accept all forms.
- L2 files record the L1 versions they were made from. June files cite L1Merge 1.4.2.1 (HG1) and
  1.4.3.1 (HG2), while the L1 on the server for June is 1.4.3.2 (track index): June L2 was produced
  from an earlier L1 processing. L1 vs L2 comparisons in June are therefore not like for like.
- FB files of June and July give `L1Merge_ProcessorVersion` = 2.1.7.2, which is the L1B-CC version.
- September files of SSM, FT and FB give L1a 1.4.4.0 together with L1b 1.4.3.1.
- SSM June files give `L1B_PX_ProcessorVersion` = `not found`; FB June files `N/A`.
- The table uses the first file of each month, so a change inside a month is not dated. Checked for L2 SSM
  on the 245 granules over Oklahoma and Kansas of 2026-08-01 to 2026-10-31 (2026-11-30): HG1 has 3.6 up to
  2026-09-11 and 3.7 from 2026-09-12; HG2 has 3.6 up to 2026-09-24 and 3.7 from 2026-09-26. From 2026-09-12
  to 2026-09-24 the two satellites carry different SSM versions. All these files cite L1Merge 1.4.4.1, and
  every L2 SSM row in the box joins an L1 LHCP epoch at the same position (46518 of 46518).

## Consequences for PySGRAS

- L2 readers walk track groups like the L1 reader; the varmap registry is keyed by product and
  L2 processor version (SI 3.1.x vs 4.0.x, FB 1.6 vs 2.x, SSM 3.4/3.6/3.7, FT 6.1 vs 6.2).
- From 2026-10-01 all products are at their newest version (SSM 3.7, FT 6.2.0, SI 4.0.1.0, FB 2.1); SSM 3.7
  starts earlier (HG1 2026-09-12, HG2 2026-09-26). A study period can contain two versions of a product:
  keep `product_version` in every table.
  L3 files currently end on 2026-10-31.

## Variable structure per version (structure check 2026-11-29)

Samples: L2 HG1 2026-06-01 H06, HG2 2026-06-16 H12 (SI only), HG1 2026-06-15 H06, HG1 2026-08-01 H06,
HG1 2026-10-01 H00; L3 SSM 2026-08-01 and 10-01, FT 2026-08-01 and 10-02, FB 2026-08 and 2026-10.
Value statistics from the first 60 track groups of each file. Local copies in `data/samples/`
(git-ignored), structure dumps in `data/samples/structure/*.json`.

General
- All times are datenum (days from January 0, 0000), as in L1. String times (`ObservationUTCMidPointTime`,
  `MeanObservationUTCTime`) are char arrays (n x 30).
- Empty dimension-scale variables appear in many groups (`FTTrack`, `DateTimeTrack`, `AGBsize`,
  `NumberOfSpecularPoints`, `NumberOfColumns`, `NumberOfRows`, `StringLength`, `DelayAxis`, `DopplerAxis`,
  `Time_Coh`, `size 1`, `size 2`). They hold zeros and are not data.
- Fill values: SI 9999 (`_FillValue`); SWS -99 (int8) and -9999.0 (float); SSM 3.7 4294967295 (uint32);
  L3 FT 255 in an attribute named `fill_value`; L3 SSM `Uncertainty` 9.97e36 (netCDF default, no attribute).
  Elsewhere missing values are NaN.
- Number of track groups per granule differs between products of the same granule
  (HG1 2026-08-01 H06: SSM 225, FT/SI/FB/SWS 229, L1 229).
- The L1 version behind a file can differ from the L1 on the server: HG1 2026-06-15 H06 SSM, FT and SI
  cite L1Merge 1.4.3.0 (server L1 1.4.3.2); August and October files cite 1.4.4.1 (as the server L1).

L2 SSM (3.4, 3.6, 3.7)
- Track group attributes: `TrackName`, `TrackIDOrbit`, `TopLeftColumn`, `TopLeftRow` (-1 in the first
  track), `Signal` (`GPS` or `Galileo`; PM5 lists `Signal` as a variable).
- Rows follow the 1 Hz specular points (same count as L2 FT for the same tracks). Soil moisture,
  reflectivity and counts are cell values repeated for every specular point of the cell (HG1 2026-08-01
  H06: 3306 rows with soil moisture, 873 distinct values). `NumIntegratedSPs_LHCP` can be 1 while
  several consecutive rows carry the same cell value.
- Variables (1D along the track): `ObservationMidPointTime`, `DataLatitude`, `DataLongitude`,
  `SoilMoisture` (%), `Uncertainty` (dB), `SSMQuality` (uint32), `Reflectivity_LHCP_dB`,
  `Reflectivity_RHCP_dB`, `NumIntegratedSPs_LHCP`, `NumIntegratedSPs_RHCP`, `AboveGroundBiomass` (ton/ha),
  `DEM_elevation` (m), `DEM_slope` (deg), `LandUseLandCover` (CCI class). `SoilMoistureMap` is a 2D
  raster per track.
- 3.7 adds `NumIntegratedSPs_LHCP5` (L5/E5 count, 0 in the sample) and `QualityFlag` (mode of the L1b
  `LowOverallQuality` in the cell), and gives `SSMQuality` the fill value 4294967295.
- `SSMQuality` bits: document bit k is bit k-1 of the integer (LSB = bit 1). Seen in 3.4 and 3.6:
  bit 1 ("any") always set together with bits 11, 12, 13, 14, 15, 17; in 3.7 only 13 and 17, without bit 1.
  Bits 2 to 10 (quality problems) were not seen in the samples.
- Valid `SoilMoisture`: 8.8 % of cells (3.4, June), 9.7 % (3.6, August), 1.9 % (3.7, October). RHCP
  reflectivity and counts are empty from 3.6. `Uncertainty` is all NaN in 3.4.

L2 FT (v6.1.2, v6.2.0)
- Same variables in both versions. L5E5 variables only in tracks with L5 channels (120 to 139 of 165 to 189).
- `FreezeThawState` 1 thaw, 3 frozen, 255 no data (no 2 seen). Valid: 7 % (June), 12 % (August),
  0.3 % (2026-10-01 H00).

L2 SI (3.1.6.0, 3.1.7.0, 4.0.1.0)
- Track group attributes as in L1 (`TrackID`, `PRN`, `SVN`, `GNSSConstellation`, `GnssBlock`,
  `ReflectionChannelNumberList`, ...).
- 3.1.x: `High_Resolution` latitudes and longitudes include values far outside the valid range
  (latitude -14120 to 3881 in HG1 2026-06-01 H06); `SIOverallQualityFlags` is 1 (bad) everywhere or empty;
  `DDMPeakQualityFlags` only in HG1 2026-06-01 H06 (all 1).
- 4.0.1.0: positions within range; `SIOverallQualityFlags` 0 good on 51 to 67 % of rows; adds
  `High_Resolution/SIOverallQualityFlagsCoherent`; no `DDMPeakQualityFlags`; root attribute
  `HighIncidenceAngleThreshold` removed.
- Water flags and probabilities use 9999 for no retrieval (56 to 70 % of rows).

L2 FB (v1.6, v2.0, v2.1)
- Same variable names in all versions, different meaning of the flags:

| Variable | v1.6 | v2.0, v2.1 |
|---|---|---|
| `Quality_Flag` | text 0 bad, 1 good; data 0 on every row with AGB (0 = good) | 0 valid, 1 outside latitude range, 2 snow, 3 non-forest, 4 invalid L1b input |
| `Accuracy_Flag` | 0 to 100 % (values up to 1458 seen) | 0 within specs, 1 out of specs, 2 not valid |
| `Uncertainty_Flag` | 0 to 100 %, one value per track | 0 low, 1 classification mismatch, 2 outlier (3 also seen) |

- The v1.6 `AGB` description names the date 2018-02-02 (template text). Valid `AGB` about 1 to 4 % of rows.

L2 SWS (OP Beta Release 9 - v0.39)
- Track level: `IntegrationMidPointTime`, `SpecularPointLat/Lon`, `QC_pass_flag` (1 OK, 0 flagged), `U10`
  (m/s), `SI` (sea ice 0/1); the same variables again in `Channel<N>/Incoherent` (N = 0..3); the track-level
  values equal Channel0.
- `QC_pass_flag` = 1 on 0 % (June), 1.2 % (August), 5.9 % (October) of rows; `U10` valid only there.
- `SI` has 0/1 values also where `QC_pass_flag` = 0 (PM5: NaN when QC fails).
- `IntegrationMidPointTime` carries an attribute named `IntegrationMidPointTime` with the text `QC Pass Flag`.

L3 SSM (3.6, 3.7)
- One group `000000` with group attributes `TopLeftColumn`, `TopLeftRow`; per-cell 1D variables plus the
  2D `SoilMoistureMap` (496 to 519 rows x 1303 to 1352 columns, a crop of the global grid).
- The points are the finite map cells in row-major order. The crop offsets are swapped: `TopLeftColumn` - 1
  is the row and `TopLeftRow` - 1 the column offset in EASE-Grid 2.0 25 km (in L2 the attributes are used
  as named). With this rule the cell of every point contains its mean observation position.
- 3.6: `QualityFlag` is the 32-bit word (PM5 `SSMQuality`). 3.7: `QualityFlag` is the mode of L1b
  `LowOverallQuality` and the 32-bit word is `SSMQuality` again; adds `NumIntegratedSPs_LHCP5`.
- `Signal` is a char variable (empty in the samples). `Uncertainty` is the netCDF default fill everywhere.
- A file is not one UTC day. The root attributes `FirstTimeStamp` and `LastTimeStamp` give 6 h for 2026-08-01
  (07-31 21:00 to 08-01 03:00) and 24 h for 2026-10-01 (09-30 21:00 to 10-01 21:00), while the cell mean
  observation times span 11.6 h (07-31 21:05 to 08-01 08:40; 2109 cells) and 29.8 h (09-30 21:00 to 10-02
  02:45; 4984 cells). Use the cell times.

L3 FT (v6.2.0)
- EASE-Grid 2.0 North (Lambert azimuthal equal area, `crs`), `x`, `y` in m (720 x 720, 25 km).
- `date` is a datenum; `InputStartDataset`, `InputEndDataset` give the granules used (3 days in the samples;
  10 days in the 2026-10-01 file, 2026-09-22 H00 to 10-01 H18).
- `QualityFlag` 0 to 239; `dnum` days since the last observation (0 to 3).

L3 FB (L3_OP_v.2.0, v.2.1)
- Groups `Auxiliary` (`LandCover`, `SPcount`), `Coordinates` (`Latitudes`, `Longitudes`), `Flags`
  (`Accuracy_Flag`, `Quality_Flag`, `Uncertainty_Flag`), `L3` (`AGB`); 2D arrays 584 x 1388
  (EASE-Grid 2.0 global 25 km). The 2026-05 file had `LandCover` at the root instead of `Auxiliary`.
- Each monthly file covers a rolling 6-month window (2026-08: 2026-03-03 to 08-31; 2026-10: 05-04 to 10-31).
- Flag descriptions in the L3 file still use the v1.6 wording, but values are codes (Quality 0 to 3,
  Uncertainty 0 to 4, Accuracy 0 to 2). They are not the L2 FB codes: `Quality_Flag` exists on every cell
  with AGB and follows the number of averaged specular points (median `SPcount` 76-84, 56-58, 13-14 and 2
  for 0, 1, 2, 3 in 2026-08 and 2026-10). Meaning to be confirmed with IFAC.
