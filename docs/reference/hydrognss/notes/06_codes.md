# 06 Codes (LandType, SnowIceCover, CoastProximity, enums)

Sources: PM5 A.4.3.2 (p.82-83), A.3.1.x; L1ATBD12 3.2.8.4 Table 3-8; FTATBD31 Table 3; FILE; DATA.
Machine-readable: `../yaml/codes.yaml`.

## LandType (track variable, uint32, FILE unit "flag")

- ESA CCI Land Cover legend (PM5 RD-2). L1ATBD12 says the 300 m CCI map; PM5 says a
  30 arcsec global NetCDF. L1ATBD12 Table 3-3 lists the Copernicus 100 m map as input. The
  codes are the CCI legend in all cases. Value at the SP only (no footprint majority,
  L1ATBD12 5.2 lists that as future work).
- Codes: 0 No data; 10, 11, 12 rainfed cropland; 20 irrigated cropland; 30 mosaic cropland;
  40 mosaic natural vegetation; 50 broadleaved evergreen; 60, 61, 62 broadleaved deciduous;
  70, 71, 72 needleleaved evergreen; 80, 81, 82 needleleaved deciduous; 90 mixed trees;
  100 mosaic tree and shrub; 110 mosaic herbaceous; 120, 121, 122 shrubland;
  130 grassland; 140 lichens and mosses; 150, 151, 152, 153 sparse vegetation;
  160 tree cover flooded fresh or brackish; 170 tree cover flooded saline;
  180 shrub or herbaceous flooded; 190 urban; 200, 201, 202 bare areas; 210 water;
  220 permanent snow and ice. Full names in codes.yaml.
- FT aggregation (FTATBD31 Table 3): croplands 10-40, forests 50-90, low vegetation 100-150,
  wetlands 160-180, open water 210, others 190, 200, 220.
- Matches `pysgras.ancillary.landcover.add_cci_labels`.

## SnowIceCover (track variable, uint32)

Source NSIDC daily snow and ice (PM5 RD-3; L1ATBD12 Table 3-3 "being implemented").
0 outside coverage area, 1 open water, 2 land without snow, 3 sea or lake ice,
4 snow-covered land. DATA (Iberia, August): 0 28 %, 1 21 %, 2 50 %.
Note: code 0 over Iberia in summer is unexpected for a hemispheric product; possibly missing
input rather than geography. Treat 0 as unknown, not as "no snow".

## CoastProximity (track variable, float32, km)

Distance of the SP from the coast (NOAA 0.04 deg grid, PM5 RD-4). Negative over land,
positive over sea (PM5 p.83; FILE and DATA agree).

## Enums (PM5 A.3.1; FILE `_units` attributes)

- `GNSSConstellation`: 0 GPS, 2 Galileo (FILE enum also 1 GLONASS, 3 BDS, 4 SBAS; not used).
- `FrontEnd` / channel group: 0 Nadir L1E1 LHCP, 1 Nadir L1E1 RHCP, 2 Nadir L5E5 LHCP,
  3 Nadir L5E5 RHCP, 4 Zenith L1E1 RHCP, 5 Zenith L1E1 LHCP (n/a), 6 Zenith L5E5 RHCP,
  7 Zenith L5E5 LHCP (n/a).
- `SignalFrequency`: NO_SIGNAL, GPS_L1, GALILEO_E1, GPS_L5, GALILEO_E5 (FILE case: `Galileo_E1`).
- `SignalPolarisation`: LHCP, RHCP.
- `TrackingMode`: 1 DirectSignalOverride, 2 OpenLoopReflection (FILE also 0 Idle).
- `FrontEndGainMode`: 0 FixedGain, 1 AutoUnmonitored, 2 AutomaticMonitored (FILE 2).
- `LNASwitchStatus`: 0 antenna, 1 reference load.
- `ClockStatus`: 0 uncorrected, 1 signal-only correction, 2 correction from fix,
  3 correction from fix with UTC.
- `AttitudeSource`: 0 on-board from ReSI status, 1 platform (nominal), 2 nominal assumed (0,0,0),
  3 GPS attitude.
- `AllocationMode`: 0 manual, 1 auto, 2 unknown. FILE value 5 (not in the enum).
- `GnssBlock`: PM5 lists 0..13 (GPS 1-9, Galileo 10-13). FILE value 204 for a Galileo SVN 221,
  so the stored coding differs from PM5. Do not decode with the PM5 table.
- `ProcessingType`: Onboard, ReplayInHardwareOnGround, SWROnGround, Ground3..5 (FILE Onboard).
- `BlackbodyType` (blackbody files): PM5 says 0 nadir, 1 zenith; FILE uses the front-end code
  0-5 (0 NadirL1E1LHCP, 1 NadirL1E1RHCP, 2 NadirL5E5LHCP, 3 NadirL5E5RHCP, 4 ZenithL1E1,
  5 ZenithL5E5), equal to the `FrontEnd` variable (09_discrepancies A23).
