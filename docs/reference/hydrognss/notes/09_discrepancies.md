# 09 Documents vs files vs PySGRAS code (2026-11-27)

FILE = HG1 2026-08-01 H06 (L1Merge 1.4.4.1). DATA = Iberia 2026-08-01..03, 9926 rows.
Status: open = to decide, ok = code consistent, done = changed on 2026-11-27 (all fix items applied).

## A. Documents vs files

| # | Item | Documents | FILE / DATA | Follow |
|---|---|---|---|---|
| A1 | L1 folder name | PM5 Table 7-3 `L1A-L1B`, A.3 paths `L1A_L1B` | `L1A_L1B` | FILE |
| A2 | L1b thresholds | LowSNR -2 dB, VeryLowSNR -8 dB, LowAGSP 5 dBi, incidence 50 deg | 0.5 dB, -5 dB, 0 dB, no incidence flag | FILE attrs |
| A3 | LowOverallQuality | VeryLowSNR OR LowAGSP OR TBD | exactly VeryLowSNR OR RFInterferenceFlag | DATA |
| A4 | RFInterferenceFlag | not documented | present, tracks low SNR | DATA |
| A5 | QC_pass_flag polarity | 1 = CA or RFI set | 0 when CA/RFI set; 1 = pass | DATA |
| A6 | PSR quality flag | name DDMPeakQualityFlags; PM5 0 = bad, IEEC 1 = bad | name PSRQualityFlags, "1:Bad" | FILE |
| A7 | PSR when window incomplete | set to 0 | never 0, flag set on 54 % | mask by flag |
| A8 | AntennaTemperatureNadir unit | K | attribute dB, values about 900 K | K |
| A9 | EIRP unit | dBW | attribute dBm, values 25-33 | dBW |
| A10 | Sigma0 unit | m2/m2 | dB (median 11.8 dB L1 LHCP) | dB |
| A11 | Tracking point row | one quarter from top | about 25 of 52 | FILE |
| A12 | SizeOfNoiseCorners | 6 | 10 | FILE |
| A13 | BoundingBoxDelay unit | "ms" (PM5), "microseconds" (ATBD) | 5360, i.e. ns | ns |
| A14 | Channel group names in DDMs.nc | channel number 1-16 | `Channel0..3` (front end) | FILE |
| A15 | DDM array order | Delay, Doppler, time | (time, Doppler, delay) | FILE |
| A16 | SignalFrequency case | `GALILEO_E1` | `Galileo_E1` | case-insensitive |
| A17 | StarTrackerBlindingFlag | 1 = blinded | 0 if blinded | FILE |
| A18 | GnssBlock, AllocationMode | enums 0-13, 0-2 | 204, 5 | do not decode |
| A19 | Blackbody cadence | PM5 nadir 10 min, zenith 100 min | (ATBD 3.1.2 swapped) | PM5 |
| A20 | Incoherent accumulations | some text 1000 | 250 | FILE |
| A21 | GPS SignalFrequency strings | `GPS_L1`, `GPS_L5` | not yet seen | doc until seen |
| A22 | TxAzimuth/ElevationTowardsSP unit | deg | attribute m/s | deg |
| A23 | `BlackbodyType` (blackbody files) | 0 nadir, 1 zenith | front-end code 0-5 (equal to `FrontEnd`: 0-3 nadir L1/L5 LHCP/RHCP, 4 zenith L1E1, 5 zenith L5E5) | FILE |
| A24 | Direct files `AntennaTemperature`, `RxTemperature` unit | K | attribute dB, values 450-2600 and about 70 | K |
| A25 | Blackbody `Delay`, `Doppler` axes | ns, Hz | attributes ns, Hz, values are pixel indices 0..51, 0..19 | indices |
| A26 | Blackbody `DDMPixelValueNoiseWholeDDM` | noise level | equals mean(DDM / 65535 x DDMOutputNumericalScaling) exactly (power counts) | DATA |
| A27 | Constellation in direct files | not stated | no constellation variable; SVN > 100 is Galileo, otherwise GPS (matches all metadata tracks of two granules) | DATA |
| A28 | Granule folder content | PM5 9.1 list | also `L1Merged1.nc` (about 200 MB), not documented and not read | open |
| A29 | L2 FT file name | `L2FT.nc` | `L2OP-FT.nc` | FILE |
| A30 | L2 FT and SWS layout | flat dimensions `FTTrack`, `DateTime` | track groups `000000..`; `FTTrack`, `DateTimeTrack` are variables in each group | FILE |
| A31 | L2 SWS wind and ice location | group `Incoherent` | variables `U10`, `SI` in the track group, plus subgroups `Channel0..3` | FILE |
| A32 | L2 FB variables | 9 variables, `OnboardLatitudes` | 11 (adds `AGBsize`, `Accuracy_Flag`), `OnBoardLatitudes` | FILE |
| A33 | L2 SSM `Signal` | listed | absent in L2 (present in L3) | FILE |
| A34 | L3 SSM names | `SSMQuality`, `NumIntegratedSP_LHCP` | `QualityFlag`, `NumIntegratedSPs_LHCP` | FILE |
| A35 | L3 FB folder and period | `FB/yyyy-MM_yyyy-MM`, 6 months | `FB/yyyy-MM`, one file per month; 2026-05 has extra `_Emanuele` and `_original` copies | FILE, read `L3OP-FB.nc` only |
| A36 | L1 version attribute names in L2/L3 | not specified | three spellings: `L1a_ProcessorVersion`, `L1a_Processor_version` (FB), `L1a ProcessorVersion` (FT) | accept all |
| A37 | L1 behind June L2 | not stated | June L2 cites L1Merge 1.4.2.1 (HG1) or 1.4.3.1 (HG2); server L1 for June is 1.4.3.2 | do not compare June L1 and L2 one to one |
| A38 | `L1Merge_ProcessorVersion` in FB 2026-06/07 | L1Merge version | 2.1.7.2 (the L1B-CC version) | ignore in FB |
| A39 | L2 SWS processor version | own L2 version | `L2_ProcessorVersion` = L1B-PX string `OP Beta Release 9 - v0.39` | FILE |
| A40 | L2 SSM, FB `L1B_PX_ProcessorVersion` in June | version string | `not found` (SSM), `N/A` (FB) | FILE |
| A41 | `SSMQuality` bit 1 ("any") | set when any other bit is set | set in 3.4 and 3.6; not set in 3.7 although bits 13 and 17 are set | decode bits 2+ only |
| A42 | L2 SSM `Signal` | variable | track group attribute (`GPS`, `Galileo`) | FILE |
| A43 | L3 SSM quality names | `SSMQuality` | 3.6 `QualityFlag` = 32-bit word; 3.7 `QualityFlag` = mode of L1b LowOverallQuality, word in `SSMQuality` | by version |
| A44 | L3 SSM `Uncertainty` | dB | 9.97e36 everywhere (netCDF default fill) | treat as missing |
| A45 | L2 SI 3.1.x coherent positions | lat/lon in degrees | values far outside +/-90 and +/-180 | mask; prefer 4.0.1.0 |
| A46 | L2 SI quality flags | 0 good, 1 bad | 3.1.x all 1 or empty; meaningful from 4.0.1.0 | by version |
| A47 | L2 FB `Quality_Flag` | 0 good, 1 bad | v1.6 file text says 0 bad, 1 good, but every row with AGB has 0 (0 = good, as PM5); v2.x codes 0 valid, 1 latitude, 2 snow, 3 non-forest, 4 invalid L1b | by version, follow DATA |
| A48 | L2 FB `Accuracy_Flag`, `Uncertainty_Flag` | `Uncertainty_Flag` 0-100 % | v1.6 percent (Accuracy up to 971); v2.x codes 0/1/2 and 0/1/2(/3) | by version |
| A49 | L2 SWS `SI` when QC fails | NaN | 0/1 values also where `QC_pass_flag` = 0 | mask with QC_pass_flag |
| A50 | L2 SWS channel variables | not described | `Channel<N>/Incoherent` repeat the track variables; track level = Channel0 | FILE |
| A51 | L3 FT fill attribute | `_FillValue` | attribute `fill_value` = 255 | FILE |
| A52 | L3 FB time window | 6 months, one file | monthly files, each a rolling 6-month window | FILE |
| A53 | L3 FB flag descriptions | as L2 | v1.6 wording, code values | see A59 |
| A54 | Track groups per product in one granule | not stated | differ (HG1 2026-08-01 H06: SSM 225, others 229) | join on track id, not on index |
| A55 | L1 version behind L2 | server L1 | HG1 2026-06-15 H06 SSM/FT/SI cite L1Merge 1.4.3.0 (server 1.4.3.2) | rows, positions, L1b flags and PSR offset still identical (notes 11); check other granules before relying on it |
| A56 | L2 SSM rows | track-wise gridded (one value per cell) | one row per 1 Hz specular point; cell values repeated for each point in the cell | count cells, not rows |
| A57 | L3 SSM crop offsets | `TopLeftRow`, `TopLeftColumn` | swapped in L3: `TopLeftColumn` - 1 = row offset, `TopLeftRow` - 1 = column offset (1-based; every cell of 2026-08-01 and 10-01); in L2 as named | FILE |
| A58 | L3 SSM points vs map | not stated | points = finite `SoilMoistureMap` cells in row-major order | FILE |
| A59 | L3 FB flag values | L2 FB codes | `Quality_Flag` 0-3 on every AGB cell, follows SPcount (median 76-84, 56-58, 13-14, 2 for 0-3); L2 codes would label 60 % of cells snow; `Accuracy_Flag` 0-2, `Uncertainty_Flag` 0-4 | keep numeric, ask IFAC |
| A60 | L3 FT input window | 10 days | varies: 2026-10-01 file 2026-09-22 H00 to 10-01 H18 (10 days), 2026-10-02 file 09-30 to 10-02 (3 days) | read from attributes |
| A61 | L2 SSM reflectivity selection | mean of the L1B reflectivity in the cell | mean of linear L1b reflectivity of the L1 LHCP points of the track in the cell with LowSNR = 0 (99.5 % of cells within 0.01 dB; count = NumIntegratedSPs_LHCP) | FILE (notes 11) |
| A62 | L2 FT flags | L1b flags | equal to L1b flags of channel 0 (L1 LHCP), L5E5 flags equal to channel 2 (L5 LHCP), 100 % | FILE |
| A63 | L2 SWS QC and sea ice | own QC | SI = NOC PX SI_flag of channel 0; QC_pass is stricter than the PX QC (every SWS pass is a PX pass, 4.65 % of PX passes are SWS passes, ocean only) | FILE |
| A64 | L2 SI quality flag | overall SI quality | not the L1 PSR quality flag (78 % agreement); SI 25 Hz table = L1 coherent channel 0 sample by sample | FILE |
| A65 | L3 SSM time span of a file | daily | not one UTC day: `FirstTimeStamp`/`LastTimeStamp` give 6 h (2026-08-01) and 24 h (2026-10-01); cell mean observation times span 11.6 h and 29.8 h and pass `LastTimeStamp` in both files | use the cell times |
| A66 | L2 SSM version in a month | not stated | 3.7 starts on 2026-09-12 (HG1) and 2026-09-26 (HG2); both versions in September, different on the two satellites for 13 days | keep `product_version`; notes 10 |
| A67 | Columns of L2 SSM tables with two versions | same columns | 3.7 files have two columns more (`l1_low_quality`, `n_sp_l5`); a Parquet folder read with `pandas.read_parquet` takes the columns of its first file and loses them (SGP box: 33 rows with the 3.7 cell quality flag set were kept by the `default` preset) | read folders with `pysgras.read_table` |
| A68 | L2 SSM without dynamic auxiliary data (SSMQuality bit 17) | lower quality, still acceptable (pre-launch r 0.77 against 0.91) | set on 30 to 44 % of the rows with soil moisture over Oklahoma and Kansas (2026-08 to 10) and on 61 to 77 % in four global granules; against SMAP L3 r 0.10 (728 cell values) where set, 0.46 (2066) where clear; the 5-day region series runs against SMAP (r -0.82) where set | preset `default` excludes bit 17, `lenient` keeps it |
| A69 | L1b reflectivity and antenna gain | LowAGSP baseline 5 dBi (files: 0 dB, A2) | reflectivity of the points with LowSNR clear rises as the gain falls (r -0.53 in a dry period; median -20.7 dB at -5 to 0 dB, -27.5 dB above 9 dB): the SNR threshold truncates the sample at low gain | `l1_cells(min_gain=5)` for series and comparisons |
| A70 | Ascending and descending passes over one region | not stated | over Oklahoma and Kansas ascending passes (H06) have a median antenna gain of 1.4 dB, descending passes (H18) 6.6 dB; this explains the 4.7 dB lower SNR and the fewer L2 retrievals of the ascending passes | report per pass direction; screen by gain |


## B. PySGRAS code vs documents and data

| # | Where | Finding | Status / proposal |
|---|---|---|---|
| B1 | varmap `eirp_dbm` | values are dBW | done: comment and docs/schema.md say dBW; column name kept for stored data |
| B2 | varmap `ant_temp_nadir` comment | unit is K | done: comment "K (PM5 p.87; file attribute dB is wrong)" |
| B3 | varmap `land_type` comment "assumed" | CCI legend confirmed | done: comment |
| B4 | varmap `snow_ice` | codes 0-4 now known | done: `ancillary.landcover.add_snow_ice_labels` |
| B5 | varmap `nbrcs` comment "dB" | ok (FILE dB) | ok |
| B6 | varmap signal regex | covers GPS_L1/GALILEO_E1/Galileo_E5 | done: case-insensitive |
| B7 | varmap / reader | root threshold attributes not stored | done: varmap `granule_attrs`, Parquet metadata, `io.read_granule_attrs` |
| B8 | flags.py docstring | PSRQualityFlags 1 = bad | done: docstring note |
| B9 | flags.py `px_qc_fail` | follows DATA, opposite of PM5 text | done: varmap and docstring comment |
| B10 | flags.py | `SystemGainSourceFlagNadir` not mapped | done: bit 12 `gain_estimate` |
| B11 | flags.py `low_quality` | = very_low_snr OR rfi in L1b 1.4.4.0 | done: documented in flags.py and quality.py |
| B12 | reader | `DDMPeakOffsetDistance` not read | done: column `psr_peak_offset` |
| B13 | quality presets | no preset masks PSR by `psr_bad` | done: preset `coherence` (psr_bad clear, psr_peak_offset <= 3) |
| B14 | quality presets | `inc_angle_max` 65 deg; L1b flag baseline 50 deg; FT uses 35 | open: keep 65, report in papers |
| B15 | quality.py comment "confirm against ATBD" | confirmed composition | done: comment |
| B16 | ddm.py | returns stored uint16 (per-DDM normalised) as "raw power counts" | done: `read_ddms(..., metadata=)`, `metadata_terms`; remote reader uses it by default |
| B17 | ddm.py `normalized(noise_rows=10)` | L1b noise = rows 0..row_sp-5 (about 0..19) + corners + +/-5 DDMs | done: `DDMSet.noise_rows()`, used by `normalized()` when no row count is given |
| B18 | ddm.py attrs | lacks TrackingOffsetDelayNs, TrackingOffsetDopplerHz, CodeDelaySpacingSamplesBetweenPixels, SpecularPathRangeOffset | done: attributes, `sp_row()`, `delay_ns()`, `doppler_hz()` |
| B19 | ddm.py constants | DELAY_SPACING 226.415 / 75.472, CHIP_NS 977.517 / 97.752 | ok (Galileo E1 chip = GPS L1 chip) |
| B20 | docs/hydrognss.md | says v0.1 reads only merged metadata and 1 MiB blocks | done: point to docs/reference/hydrognss, update block size (128 KiB), DDM reader |
| B21 | open questions of the project | LandType/SnowIceCover meanings open | resolved (06_codes.md) |

## C. Processor versions in the archive (checked 2026-11-28)

The full track index (1179 granules, 2026-06-01 to 2026-11-27) shows two L1Merge versions:
1.4.3.2 (272 granules, 2026-06 to mid 2026-07) and 1.4.4.1 (from 2026-07). Structure compared on
HG1 2026-06-15 H06 (1.4.3.2) and HG1 2026-08-01 H06 (1.4.4.1) with `pysgras inspect`.

| Item | 1.4.3.2 | 1.4.4.1 |
|---|---|---|
| L1a / L1b / CX / CC versions | 1.4.3.0 / 1.4.3.0 / 2.1.5.3 / 2.1.7.2 | 1.4.4.0 / 1.4.4.0 / 2.1.5.4 / 2.1.8.7 |
| L1B-PX version | OP Beta Release 9 - v0.39 | same |
| FPGAVersion | 28.3 | 27.3 |
| L1b thresholds | LowSNR 0.5, VeryLowSNR -5, LowAGSP 0, Kurtosis 4, HighIncidenceAngle 50 deg | same, no incidence threshold |
| Track variable `HighIncidenceAngle` | present (uint8) | absent |
| Root variable `NavigationValidity` | absent | present |
| Incoherent `ReceiverFrontEndGainSettingNadirBB` | absent | present |
| Coherent group | 10 CC variables (PercentageCoherenceCoefficient, Time_CoherentInt, CoherenceCoefficient, NormalizedAmplitude, HighSamplingRateReflectivity, WF_CoherenceFlag, Latitudes/Longitudes/Incidence_CoherentInt, Time_Coh) | 26 (adds SelectedLag, SourceStartIndex, SelectedLagAmplitude, MeanIQPower, DDMCentrePixelSNR, CentreDopplerPeakDelayOffset, DDMPeakDopplerOffset, DDMPeakDelayOffset and 1 Hz values broadcast to 25 Hz) |

All variables mapped in `l1_merged_v1.yaml` exist in both versions (reader `varmap_missing` empty on both),
so both use varmap v1 through `varmaps/registry.yaml`. `HighIncidenceAngle` is not mapped as a flag
bit: it would read 0 (not "unknown") for 1.4.4.1 files; presets filter on `inc_angle` instead.
The coherent-channel reader (`pysgras.missions.hydrognss.coherent`) uses the common variables
and treats the 1.4.4.1 extras as optional. `Time_Coh` is an empty dimension scale in both versions.

25 Hz sample coverage (checked 2026-11-29 on the same two granules, all channels):

| Item | L1B-CC 2.1.7.2 (1.4.3.2) | L1B-CC 2.1.8.7 (1.4.4.1) |
|---|---|---|
| Samples per channel | not tied to the 1 Hz epochs (e.g. 4786 samples, 8 epochs) | 25 per 1 Hz epoch |
| Channels with samples outside the 1 Hz time span | 403 of 652 | 0 of 773 |
| Largest distance from the 1 Hz path (latitude) | up to 6.5 deg | 0.034 deg |
| `WF_CoherenceFlag` = (`CoherenceCoefficient` >= 0.6) | all 7.6 million samples | all samples |
| Empty `Coherent` groups (no `Time_CoherentInt`) | 4 | 0 |

So in 2.1.7.2 the 25 Hz samples cannot be screened with the 1 Hz positions or the track index:
the reader then screens every channel on its own positions (`stats["screening"] == "samples"`).
The varmap `coherent.confined_versions` lists the L1B-CC versions screened by track.

