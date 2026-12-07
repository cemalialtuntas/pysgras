# HydroGNSS data

Source: HydroGNSS PDGS Product Manual v5 (12/03/2026), hydrognss.org.

- Access: SFTP `sftp.hydrognss.org`, port 2222, registered users.
- Layout: `HydroGNSS-<n>/L1A_L1B/<yyyy-MM>/<dd>/H<hh>/`, plus `L2OP-*` folders and `L3Products/`.
- Granules: 6 h, named by centre hour (H00, H06, H12, H18), each covering centre +/- 3 h.
- L1 files per granule: `metadata_L1_merged.nc` (L1a + L1b + L1b_ext metadata),
  `DDMs.nc` (1 Hz incoherent DDMs), `CoherentMeasurements.nc` (250 Hz coherent channel),
  direct-signal and blackbody files.
- Incoherent DDM: 52 delay x 20 Doppler bins, 1 Hz; L1/E1 and L5/E5a; LHCP and RHCP.
- L1B-PX (NOC) a posteriori calibration applies initially to L1/E1 LHCP only.
- L2: SSM, FT, SI, FB, SWS. L3: SSM, FT, FB (EASE-Grid 2.0, 25 km).

Confirmed L1 merged structure (2026-08 files): root per-epoch receiver data (1 Hz, incl.
sub-satellite point and `ActiveTracks0..7`), one group per track with specular point geometry,
`Channel0..3` groups (attrs `SignalFrequency`, `SignalPolarisation`) and `Incoherent` / `Coherent`
sub-groups. Time stamps are MATLAB datenum. See `varmaps/l1_merged_v1.yaml`.

Access over SFTP is latency bound (about 70 ms per request from Istanbul), so PySGRAS reads files in
place through a block cache (default 128 KiB blocks, 64 KiB requests) with pipelined requests, probing
each track by latitude first, then longitude. The root `ActiveTracks` prefilter is disabled (its ids do
not match track group ids).

PySGRAS reads `metadata_L1_merged.nc` into the canonical table (1 Hz) and into a 25 Hz table of the
coherent channel, selected DDMs from `DDMs.nc` (`pysgras.missions.hydrognss.read_ddms`, optionally
scaled to power counts with the metadata), the direct-signal and blackbody files, and the L2 and L3
products (see [Level 2 and Level 3 products](l2-l3.md)).

A set of DDMs gives the power over the noise floor in dB with `DDMSet.power_db()`, and
`pysgras.plot.ddm_map` draws one map with its delay and Doppler axes (`ddm_arrays` takes the arrays
of one map from the set). `examples/03_ddm.ipynb` shows three maps with a common colour scale.

Reference notes extracted from the official documents (product manual, ATBDs), with variables, flags,
codes and the known conflicts between documents and files: `docs/reference/hydrognss/`.
Key points:

- L1b flag thresholds are file attributes (2026 files: LowSNR 0.5 dB, VeryLowSNR -5 dB, LowAGSP 0 dB).
- `LowOverallQuality` = VeryLowSNR OR RFInterferenceFlag in L1b 1.4.4.0 data.
- NOC PX (`RFI_flag`, `CA_flag`, `QC_pass_flag`, CM2 Gamma and sigma0) covers L1/E1 LHCP over ocean only.
- `EIRP` is dBW and `AntennaTemperatureNadir` is K, whatever the unit attributes say.
