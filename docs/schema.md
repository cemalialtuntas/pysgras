# Canonical schema

| Column | Type | Unit | Notes |
|------------------------------|----------------------|--------|----------------------------------------|
| time | datetime64[ns, UTC] | | required |
| mission, sat_id, granule_id | category | | required |
| product_version | category | | |
| track_id | int32 | | -1 if unknown |
| channel | int16 | | -1 if unknown |
| gnss_system | category | | GPS, Galileo |
| prn | int16 | | |
| signal | category | | L1 (L1/E1), L5 (L5/E5a) |
| pol | category | | LHCP, RHCP |
| sp_lat, sp_lon | float64 | deg | required; lon in [-180, 180) |
| inc_angle | float32 | deg | |
| reflectivity | float32 | dB | |
| nbrcs | float32 | dB | |
| snr | float32 | dB | |
| coherence | float32 | 1 | |
| qflags | uint64 | | bit mask, see `pysgras.missions.hydrognss.flags.FLAG_BITS` |

Flag bit order is part of the stored format: new flags are appended, never reordered.

## HydroGNSS extra columns (varmap `l1_merged_v1.yaml`)

Kept after the canonical columns. Units follow the PDGS Product Manual v5, not the file
attributes where those are wrong (see `docs/reference/hydrognss/notes/09_discrepancies.md`).

| Column | Native | Unit |
|----------------------------|----------------------------------------|----------------------------------------|
| svn, channel_id | track `SVN`, channel `ChannelID` (ZTC 1-16) | |
| land_type | `LandType` | ESA CCI LC code |
| snow_ice | `SnowIceCover` | NSIDC code 0-4 (`add_snow_ice_labels`) |
| coast_km | `CoastProximity` | km, negative over land |
| reflection_height | `ReflectionHeight` | m above WGS-84 |
| coherency | `Coherency` (IEEC CX) | -1 unknown, 0, 1 |
| reflectivity_px, nbrcs_px | `ReflectionCoefficientAtSP_CM2`, `Sigma0_CM2` (NOC PX) | dB, arbitrary offset |
| antenna_gain_db | `AntennaGainTowardsSpecularPoint` | dBi |
| eirp_dbm | `EIRP` | **dBW** (name kept for stored data; file attribute says dBm) |
| reflected_power_db | `MeasuredReflectedSignalPower` | dBW |
| noise_mean, noise_pixel | `MeanNoise`, `DDMPixelValueNoise` | power counts |
| noise_kurtosis | `NoiseKurtosis` | excess kurtosis |
| ant_temp_nadir | `AntennaTemperatureNadir` | K (file attribute says dB) |
| psr_peak_offset | `DDMPeakOffsetDistance` (IEEC CX) | pixels |
| coherent_fraction | Coherent `PercentageCoherenceCoefficient` (IEEC CC) | share 0..1 of 25 Hz samples with CC >= 0.6 in the DDM second |

Each granule file also stores the source root attributes (processor versions, L1b flag
thresholds) as Parquet metadata: `pysgras.io.read_granule_attrs(path)`.

## Coherent-channel table (25 Hz, `read_coherent`, `pysgras read --coherent`)

One row per 40 ms coherent group of one channel, from `/<track>/Channel<N>/Coherent`. It is a
separate table, not the canonical 1 Hz schema. A global read of one granule gives 7 to 20 million
rows (about 0.5 to 2 GB in memory), so use an AOI or `channels`.

| column | file variable | unit |
|----------------------------|----------------------|--------------------------------------------------|
| time | `Time_CoherentInt` | UTC |
| track_id, channel, signal, pol, channel_id, prn, svn, gnss_system | group names and attributes | |
| sp_lat, sp_lon, inc_angle | `Latitudes_`, `Longitudes_`, `Incidence_CoherentInt` | deg |
| coherence_coef | `CoherenceCoefficient` | 0..1 |
| coherent_flag | `WF_CoherenceFlag` | 1 if coherence_coef >= 0.6 |
| norm_amplitude | `NormalizedAmplitude` | |
| hsr_reflectivity | `HighSamplingRateReflectivity` | dB |

Only in L1Merge 1.4.4.1 (columns absent otherwise): `selected_lag`, `source_start_index`,
`selected_lag_amplitude`, `mean_iq_power` (raw counts) and values broadcast from the nearest DDM:
`snr`, `centre_pixel_snr` (dB), `centre_doppler_peak_delay_offset`, `ddm_peak_doppler_offset`,
`ddm_peak_delay_offset` (pixels), `antenna_gain_db`, `eirp_dbm` (dBW), and the uint8 flags
`low_quality`, `low_snr`, `very_low_snr`, `rfi`, `direct_signal_in_ddm`.

## Calibration tables (L1a, `pysgras calib`)

Readers in `pysgras.missions.hydrognss.calibration`, variable map `varmaps/l1a_aux_v1.yaml`. Both tables are flat, one row per record.

`read_direct_signal` (`directSignalPower{L1E1,L5E5}.nc`): one row per second and transmitter
tracked by the zenith antenna, about 270 000 (L1/E1) and 125 000 (L5/E5) rows per granule.
Columns: `time`, `signal`, `prn`, `svn`, `gnss_system` (from SVN), `gnss_block`, gain mode and
codes, ADC metrics, `signal_power` and `noise_power` (power counts), `sys_gain_db` and its
temperature and AGC compensations, receiver gain settings (dB), `ant_temp_k`, `rx_temp_k`
(K; the file attributes say dB), `gain_estimate`, `power_at_antenna_dbw`, `rx_gain_to_tx_dbi`,
`eirp_modelled_dbw` (CM1), `eirp_measured_dbw` (CM3), `tx_gain_to_rx_db`, Rx-Tx and Tx-Rx
azimuth and elevation, `tx_yaw_deg`, `in_eclipse`, `zenith_bb_switch`, attitude and the seven
internal temperatures (`temp_*_c`). `tx_modified_yaw` exists only in L1a 1.4.4.0.

`read_blackbody` (`blackbody{Nadir,Zenith}*.nc`): one row per blackbody DDM. Columns: `time`,
`event` (burst number), `front_end`, `front_end_name`, `bb_type`, `prn`, `channel`,
`noise_whole_ddm` (power counts, the mean of the scaled DDM), `ddm_scaling`, `lna_temp_c`, gain
settings, ADC metrics, integration settings, tracking offsets, receiver position and the internal
temperatures. `read_blackbody_ddms` returns the DDMs in power counts, shape (n, Doppler 20,
delay 52). `read_blackbody_dir` joins the six files of a granule folder.

## Version of the stored format

`pysgras.SCHEMA_VERSION` (now `1.0`) is the version of the tables that PySGRAS stores. Every Parquet file
written by the package holds it in its metadata under `pysgras.schema_version`, next to the package version
under `pysgras.version`:

```python
import pysgras
pysgras.read_schema_version("data/sample/points")     # '1.0', or None for a table of PySGRAS 0.4 and older
```

The first number changes when a column is removed or changes its type, unit or meaning. The second number
changes when columns or flag bits are added. Tables without a version and tables of an older second number
read as before. A table whose first number is higher than the one of the installed package gives a warning.
