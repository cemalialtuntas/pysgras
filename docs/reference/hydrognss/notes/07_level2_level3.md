# 07 Level 2 and Level 3 products

Sources: PM5 10, 11, A.7, A.8 (p.94-117); SSMATBD29 3.2, 3.4, 3.7.4, 3.8; FTATBD31 2.2.2.4,
2.2.3.5; FBATBD160 5; IEECATBD47 5.2.3; SWSATBD21 3.3 to 3.5.
Machine-readable: `../yaml/l2_products.yaml`. None of these readers exist in PySGRAS yet.
This note follows the documents. Real files differ in several points: see `10_l2_inventory.md`
and `09_discrepancies.md` (A29 onward).
All times are datenum (days from 0000-01-00) unless stated.

## L2OP-SSM, soil moisture (Sapienza), `L2OP-SSM.nc`

- Track-wise but gridded per track ("L2G"): reflectivity averaged in EASE-Grid 2.0 cells
  (baseline 25 km; 12.5 and 9 km configurable), 6 h segments.
- Per-track attributes `TopLeftColumn`, `TopLeftRow` locate a cropped raster in the global grid.
- Variables: `ObservationMidPointTime`, `ObservationUTCMidPointTime` (string), `GridResolution`
  (km), `DataLatitude`, `DataLongitude`, `SoilMoisture` (100 x m3/m3, i.e. %),
  `SoilMoistureMap` (raster), `NumIntegratedSPs_LHCP`, `NumIntegratedSPs_RHCP`,
  `Uncertainty` (dB, 10 log10(1 + std/mean) of linear reflectivity), `SSMQuality`
  (PM5 uint8 "8 bits", SSMATBD29 32-bit word, bits below), `Reflectivity_LHCP_dB`,
  `Reflectivity_RHCP_dB` (mean of linear values), `AboveGroundBiomass` (t/ha),
  `DEM_elevation`, `DEM_slope`, `LandUseLandCover`, `Signal`.
- Final check: SSM <= -0.1 discarded, clipped to 0, > 0.5 clipped to 0.5, >= 0.6 discarded.
- `SSMQuality` bits (bit 1 = any of the following): 2-4 high reflectivity std (L1 LHCP,
  L1 RHCP, L5 LHCP), 5-7 low mean SNR (same channels), 8 high DEM elevation, 9 high slope,
  10 large distance between absolute and bounded peak, 11 clipped at minimum, 12 clipped at
  maximum, 13 single-pol algorithm, 14 dual-pol single-frequency, 15 dual-frequency single-pol,
  16 MODIS auxiliary used, 17 no dynamic auxiliary, 18 high mean coherence (water), 19+ TBD.
  Bit numbering starts at 1 in the document; confirm LSB mapping on a real file.
- L3 (`L3OP-SSM.nc`): same content, both satellites, daily file (PM5 11.1 says rolling 3 days),
  dims `NumberOfPoints`, `NumberOfColumns`, `NumberOfRows`; variables `MeanObservationTime`,
  `DataMeanLatitude/Longitude`, `SoilMoisture`, `SoilMoistureMap`, ...

## L2OP-FT, freeze/thaw (FMI), `L2FT.nc`

- Track-wise, same structure as L1b (dimension `FTTrack`).
- `FreezeThawState` (E1/L1) and `FreezeThawStateChannelL5E5`: 1 thaw, 3 frozen, 255 no data,
  2 reserved. Plus `IntegrationMidPointTime`, `SpecularPointLat/Lon`, L1b flags per band
  (`LowOverallQuality`, `LowAGSP`, `LowSNR`, `VeryLowSNR`, and `...ChannelL5E5` in PM5,
  `...L5E5` in FTATBD31).
- Uses `ReflectionCoefficientAtSP`, incidence < 35 deg, Northern Hemisphere only.
- L3 (`L3OP-FT.nc`): EASE-2 north polar 25 km, 720 x 720 (`x`, `y`, `crs`), 10-day window,
  `date`, `FreezeThawState`, `QualityFlag` (uint8, bits eddccbba: a data available,
  bb days since last obs, cc number of obs, dd reflectivity std vs frozen-thaw contrast,
  e closeness to reference), `dnum` (days since last obs) and L5E5 variants.

## L2OP-SI, surface inundation (IEEC), `L2OP_SI.nc`

- Track groups without own variables, each with `High_Resolution` (coherent, 40 ms) and
  `Low_Resolution` (1 Hz) subgroups.
- High: `Time_CoherentInt`, `WaterFlagCoherent` (0 land, 1 water), `WaterProbabilityCoherent`,
  `Latitudes_CoherentInt`, `Longitudes_CoherentInt`.
- Low: `IntegrationMidPointTime`, `SpecularPointLat/Lon`, `DDMPeakOffsetDistance`,
  `DDMPeakQualityFlags`, `WaterFlagIncoherent`, `WaterProbabilityIncoherent`,
  `SIOverallQualityFlags`. Water flag = probability >= 0.5 (random forest on PSR,
  reflectivity, land cover, roughness). L1-LHCP only in the current version.
- Resolution about 20 km (incoherent), about 1 km (coherent) (IEECATBD47 Table 6).

## L2OP-FB, forest biomass (IFAC), `L2OP-FB.nc` (+ KMZ)

- Track variables: `AGB` (t/ha), `IntegrationMidPointTime`, `LandCover`, `OnboardLatitudes`,
  `OnboardLongitudes` (sub-satellite), `SpecularPointLatitudes`, `SpecularPointLongitudes`,
  `Quality_Flag` (0 good, 1 bad), `Uncertainty_Flag` (0-100 %, 100 = most reliable).
- L3 (`L3OP-FB.nc`): 6-month EASE-Grid 25 km map; groups `Coordinates` (`Latitudes`,
  `Longitudes`), `L3` (`AGB`, 0-1000 t/ha), `Flags` (`Quality_Flag`, `Uncertainty_Flag`).
- PM5 A.7.2.1 copies SSM attribute text (processor name SMART, Sapienza); ignore those values.

## L2OP-SWS, ocean wind and sea ice (NOC), `L2OP_SWS.nc`

- Dimension `DateTime`; root `IntegrationMidPointTime`, `QC_pass_flag`, `SpecularPointLat/Lon`,
  `U10`, `SI`; `Incoherent` group with `U10` (m/s, 0-20, NaN outside or if QC fails) and `SI`
  (0 ocean, 1 sea ice, NaN if QC fails; only |lat| > 45 deg).
- L1/E1 LHCP only; SP > 25 km from coast; SNR > 2.2 dB. GMF two-term exponential, trained
  on ASCAT.
