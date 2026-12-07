# 02 L1 file structure (L1a, L1b, L1b_ext, merged)

Sources: PM5 A.3 to A.6 (p.56-94), FILE (structure of real files listed with `pysgras inspect`).
Machine-readable list: `../yaml/l1_merged_variables.yaml`.

## Hierarchy (PM5 A.3.1.1 p.57, A.4.1 p.76)

```
metadata_L1_merged.nc
  root attributes            processor versions, thresholds, FileIDCode, time span
  root variables             per-epoch receiver data, 1 Hz (dimension = epochs of the segment)
  /<TrackID 6 digits>        track attributes + per-epoch geometry of one reflection track
    /Channel<FE>             FE = nadir front-end number 0..3
      /Incoherent            1 Hz L1a/L1b/PX/CX observables and flags
      /Coherent              coherent channel products (CC), 25 Hz arrays + 1 Hz summary
```

- Track group name: zero-padded TrackID (`000000`, ...). TrackID restarts at 0 every 6 h
  segment (PM5 A.3.1.4.1). `TrackIDOrbit` exists only in simulator (E2ES) products.
- Channel group name (PM5 A.3.1.4.3): `Channel<front end>`:
  0 Nadir_L1E1_LHCP, 1 Nadir_L1E1_RHCP, 2 Nadir_L5E5_LHCP, 3 Nadir_L5E5_RHCP.
  `ChannelID` attribute (1..16) is the ZTC hardware channel, not the group index.
  FILE: Channel2 has ChannelID 9, Channel0 has 1, Channel3 has 2, Channel1 has 8.
- PM5 A.3.2.3.1 and A.4.3.3 say channel groups in DDMs.nc and L1b are "channel number 1 to 16".
  FILE (DDMs.nc and merged): groups are `Channel0..3` (front end). Use front-end numbering.
- A track has 2 channels (L1/E1 only, e.g. GPS without L5) or 4 channels.
- Up to 8 simultaneous tracks; `ActiveTracks0..7` (-1 when unused), nominal 4 (PM5 A.3.1.3).

## Root (per epoch) variables (PM5 A.3.1.3 p.59-62)

Time (`IntegrationMidPointTime` datenum, GPS weeks/seconds, start/end ticks), clock status,
receiver ECEF position/velocity (m, m/s, WGS-84, 1 Hz from GL log), sub-satellite lat/lon,
GDOP, attitude roll/pitch/yaw and their uncertainties (deg), attitude source, eclipse flag,
`InternalTemperatures0..6` (deg C; 0 LHCP nadir LNA, 1 RHCP nadir LNA, 2 zenith LNA,
3 FE0, 4 FE1, 5 zenith antenna, 6 nadir antenna), `ActiveTracks0..7`, `NumberOfTracks`,
`RxTemperature` (K, L1/E1 LHCP), zenith ADC metrics, blackbody switch states.

## Track attributes (PM5 A.3.1.4.1 p.62-63)

`TrackID`, `ReflectionChannelNumberList` (front ends in the track), `MasterNavChannelNumber`,
`GNSSConstellation` (0 GPS, 2 Galileo), `PRN`, `SVN`, `GnssBlock`, `AllocationMode`.

## Track variables (per epoch) (PM5 A.3.1.4.2 p.63-64 L1a, A.4.3.2 p.79-83 L1b)

- L1a on-board: `GNSSBroadcastPosition/Velocity*`, `OnBoardReflectionHeight`,
  `OnBoardDemHeight`, `OnBoardGeoidHeight` (m), `OnBoardSpecularPointPosition*` (ECEF m),
  `OnBoardSpecularPointLat/Lon`, `OnBoardDelayReferencedToDirectGeom` (ns),
  `OnBoardAtmosphericDelayL1E1/L5E5` (ns, ionosphere only, both legs).
- L1b ground: `TransmitterPosition/Velocity*` (from IGS RINEX broadcast ephemeris),
  `TxAzimuthTowardsSP`, `TxElevationTowardsSP` (deg; FILE unit attribute says m/s, wrong),
  `GNSSTransmitterYaw`, `SpecularPointPosition*` (copied from on-board),
  `SpecularPointLat/Lon` (PM5 says recomputed with RINEX orbits; L1ATBD12 3.2.2 says
  not recomputed at L1b in the current processor), `ReflectionHeight` (m above WGS-84 from
  ground DEM/geoid), `DelayReferencedToDirectGeom`, `AtmosphericDelayL1E1/L5E5`,
  `SpecularPathRangeOffset` (ns, per-DDM delay correction of the tracking point),
  `SPIncidenceAngle` (deg, from WGS-84 ellipsoid normal), slope angles and displacements,
  `SPElevationORF/SPAzimuthORF/SPElevationARF/SPAzimuthARF` (deg), `HighIncidenceAngle`
  (flag; FILE: not present), `LandType`, `SnowIceCover`, `CoastProximity` (see 06_codes.md).

## Channel attributes (PM5 A.3.1.4.4 p.65-66)

`ChannelID` (1..16), `TrackID`, `SignalFrequency`, `SignalPolarisation` (LHCP/RHCP),
`TrackingMode` (1 DirectSignalOverride, 2 OpenLoopReflection), `FrontEnd` (0..3 nadir,
4..7 zenith), `SamplingFrequency` (Hz, FILE 53e6), `FrontEndGainMode`,
`FrontEndGainControlSetting`, `LNASwitchStatus` (0 antenna, 1 reference),
`NumberOfZTCChannelReallocations`.

- `SignalFrequency` documented values: `NO_SIGNAL`, `GPS_L1`, `GALILEO_E1`, `GPS_L5`, `GALILEO_E5`.
  FILE: `Galileo_E1`, `Galileo_E5` (mixed case). Match case-insensitively.
- FILE: all four channel groups carry the full attribute set; `FrontEnd` equals the group
  index (Channel1 has FrontEnd 1, RHCP). Polarisation can also be derived from the front end.
- FILE enum strings come from the SSTL code (`..._units` attributes) and include values not in
  PM5: `TrackingMode` 0 Idle; `GNSSConstellation` 1 GLONASS, 3 BDS, 4 SBAS.

## Incoherent group attributes (PM5 A.3.1.4.6.1 p.66-67)

`DelayResolution` (ns), `CodeDelaySpacingSamplesBetweenPixels`, `DopplerResolution` (Hz),
`IncoherentIntegrations`, `NumberOfDelayPixels`, `NumberOfDopplerPixels`,
`TrackingOffsetDelayNs`, `TrackingOffsetDelayInPixels`, `TrackingOffsetDopplerHz`,
`TrackingOffsetDopplerInPixels`. Values in 03_ddm.md.

## Incoherent group variables (1 Hz)

- L1a (PM5 A.3.1.4.6.2 p.67-68): ADC metrics, `DDMOutputNumericalScaling` (max pixel before
  16-bit scaling, power counts), RF/IF gain codes.
- L1b (PM5 A.4.3.3.3.1 p.83-88): antenna gain (AGSP and min/max), noise terms
  (`DDMPixelValueNoise`, `NoiseRows`, `MeanNoise`, `NoiseKurtosis`, `MeanNoiseHighDoppler`),
  `DDMMaxPixelBounded`, `DDMSNRAtPeakSingleDDM`, powers, `EIRP` and `_CM1/_CM2/_CM3`,
  `ReflectionCoefficientAtSP` and CM variants, `ReflectionCoefficientUnbounded`, `Sigma0`
  and CM variants, `Sigma0Area`, system gain terms, `AntennaTemperatureNadir`,
  `AntennaTemperatureExternalReference`, `RxTemperatureNadir`, transmitter gains,
  flags `DirectSignalInDDM`, `LowAGSP`, `LowSNR`, `VeryLowSNR`, `HighNoiseKurtosis`,
  `LowOverallQuality`.
- FILE extras not in PM5: `DDMInterferenceMetricPeakDelayWidth`, `RFInterferenceFlag`,
  `ReceiverFrontEndGainSettingNadirBB`, `GnssTransmitterGainTowardsRx`,
  `DelayAxis` (52), `DopplerAxis` (20).
- NOC PX (PM5 A.5.1 p.88-90): `SI_flag`, `Sigma0_CM2`, `ReflectionCoefficientAtSP_CM2`,
  `TEC`, `REC`, `QC_pass_flag`, `RFI_flag`, `CA_flag`.
- IEEC CX (PM5 A.5.2 p.90-92): `PowerSpreadRatio`, `Coherency`, `DDMPeakOffsetDistance`,
  `DDMPeakQualityFlags` (FILE name: `PSRQualityFlags`).
- There is no L1b coherent metadata (PM5 A.4.3.3.4).

## Coherent group (PM5 A.3.1.4.7, A.5.3 p.92-94)

- Attributes: `CoherentIntegrationTime` (ms, FILE 4.0), `NumberOfPixelsInMeasurementGroup`
  (3), `OutputBitsPerPixel` (16), `CurrentSpacingBetweenCoherentPixels` (FILE 0),
  `SamplingFrequencyHz`, `TrackingOffsetDelayNs`, `TrackingOffsetDopplerHz`.
- IEEC CC variables at 25 Hz (40 ms): `Time_CoherentInt`, `CoherenceCoefficient`,
  `WF_CoherenceFlag` (CC >= 0.6), `Latitudes_CoherentInt`, `Longitudes_CoherentInt`,
  `Incidence_CoherentInt`, `HighSamplingRateReflectivity`, `NormalizedAmplitude`;
  1 Hz `PercentageCoherenceCoefficient` (share of CC above 0.6 within each DDM second).
- FILE extras: `SelectedLag`, `SourceStartIndex`, `SelectedLagAmplitude`, `MeanIQPower`,
  `DDMCentrePixelSNR`, `CentreDopplerPeakDelayOffset`, `DDMPeakDopplerOffset`,
  `DDMPeakDelayOffset`, and 1 Hz values broadcast to 25 Hz (`DDMSNRAtPeakSingleDDM`,
  `LowOverallQuality`, `LowSNR`, `VeryLowSNR`, `RFInterferenceFlag`, `DirectSignalInDDM`,
  `AntennaGainTowardsSpecularPoint`, `EIRP`).

## Root attributes (merged) (PM5 A.3.1.2, A.4.2, A.5, A.6)

Name, dates, `License`, `FileIDCode`, `DataTag`, `SourceConstellation` (HYDROGNSS),
`SourceNumber` (1 or 2), `ProcessingType` (Onboard), processor versions
(`L1a_`, `L1b_`, `L1B_PX_`, `L1B_CX_`, `L1B_CC_`, `L1Merge_ProcessorVersion`),
`IncoherentMeasurementFrequency` (1 Hz), `GpsUTCOffset`, `FirstTimeStamp`, `LastTimeStamp`,
L1b settings `BoundingBoxDelay`, `BoundingBoxDoppler`, `SizeOfNoiseCorners`,
`NumberOfNoiseDDMs`, `LowAGSPThreshold`, `LowSNRThreshold`, `VeryLowSNRThreshold`,
`HighIncidenceAngleThreshold` (FILE: absent), `HighNoiseKurtosisThreshold`.
Values in 05_quality_flags.md. Read thresholds from the file; do not hard-code.

## Other L1a files

- `DDMs.nc` (PM5 A.3.2): same track/channel groups; `Incoherent/DDM` uint16 plus `Delay`,
  `Doppler` index axes and `IntegrationMidPointTime`. FILE shape (time, 20, 52), i.e.
  (time, Doppler, delay); PM5 lists dimensions as Delay, Doppler, time. See 03_ddm.md.
- `CoherentMeasurements.nc`: `IValues`, `QValues` (int16, 3 lags per 4 ms sample),
  `CoherentIntegrationMidPointTime`; power = I^2 + Q^2 (PM5 A.3.2.3.1.3).
- Blackbody files (PM5 A.3.3): file-level time series incl. `DDMPixelValueNoiseWholeDDM`.
- Direct signal files (PM5 A.3.4): zenith power, gains, `AntennaTemperature` (K),
  `SystemGainCorrected`, `EIRPtoReceiverModelled` (CM1), `EIRPtoReceiverMeasured` (CM3).
