# 08 Receiver antenna pattern workbooks

Sources: ANT_FM1_NADIR, ANT_FM2_NADIR, ANT_EQM_ZENITH (xlsx, CCDB format); PM5 5.1.1, 5.1.2.

- Each workbook: sheets `Cover Sheet`, `Info`, then one sheet per port and frequency.
  Nadir (FM1, FM2): `LHCP Port, 1176.45MHz`, `RHCP Port, 1176.45MHz`, `LHCP Port, 1575.42MHz`,
  `RHCP Port, 1575.42MHz`. Zenith (EQM on SQM propbox with dummy panels): RHCP port only,
  both frequencies.
- Columns: `Theta`, `Phi`, `LHC Mag dB`, `LHC Phase`, `RHC Mag dB`, `RHC Phase`.
  64980 rows = 361 theta (-180..180 deg, 1 deg) x 180 phi (0..179 deg, 1 deg).
  Co-polar column of an LHCP port is `LHC Mag dB`; the other is the cross-polar response.
- Measured installed on the satellite at BAe Systems AI Labs (Great Baddow), near field to
  far field. Gain reference (dBi vs normalised) is not stated in the sheet header; check the
  cover sheet before absolute use.
- PM5 Table 5-2 peak installed gains (dBi): FM1 L1 LHCP 10.8, L1 RHCP 11.1, L5 LHCP 11.0,
  L5 RHCP 11.3; FM2 12.3, 12.0, 11.5, 11.6. Beamwidth (-6 dB, full) 40 deg L1, 53 deg L5.
  Cross-polar rejection > 20 dB at boresight, about 12 dB across the beam.
- Zenith: about 7 dBi (L1), 4 dBi (L5).
- Which flight model flies on HydroGNSS-1 and HydroGNSS-2 is not stated in these files
  (PFM = FM1 likely HydroGNSS-1; to confirm).
- The L1b processor uses its own 1 x 1 deg antenna gain map (`*.xagm`) to compute
  `AntennaGainTowardsSpecularPoint`; cross-polar terms are not used operationally
  (L1ATBD12 3.2.3). Use these workbooks for independent checks (e.g. RHCP cross-pol leakage).
