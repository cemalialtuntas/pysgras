# 03 Delay Doppler Map (DDM)

Sources: PM5 5.1.5 Table 5-4 (p.25-26), 5.2.2 (p.27-29), A.3.1.4.6, A.3.2 (p.69-72);
L1ATBD12 Table 3-1, 3.2.2.1, 3.2.4.2, 3.2.4.3, Appendix B.1; IEECATBD47 4.1.2, 4.2.2; FILE.
Machine-readable: `../yaml/ddm_config.yaml`.

## Nominal ZTC configuration (PM5 Table 5-4, L1ATBD12 Table 3-1)

| Setting | L1/E1 | L5/E5a |
|---|---|---|
| Coherent integration | 4 ms | 4 ms |
| Incoherent accumulations | 250 | 250 |
| DDM output rate | 1 Hz | 1 Hz |
| Delay pixels | 52 (TDS-1/CYGNSS 128) | 52 |
| Delay spacing | 12 samples, 226.44 ns, 67.93 m | 4 samples, 75.48 ns, 22.64 m |
| Doppler pixels | 20 | 20 |
| Doppler spacing | 125 Hz (500 Hz if 1 ms) | 125 Hz |
| Sampling frequency | 53 MHz (18.87 ns, 5.661 m per sample) | same |
| Coherent channel | 250 Hz, 3 delay points | same |

- FILE: `DelayResolution` 226.4151 ns (L1/E1), 75.4717 ns (L5/E5), i.e. 12/53e6 and 4/53e6 s.
  `DopplerResolution` 125 Hz, `IncoherentIntegrations` 250, 52 x 20.
- PM5 5.2.2 and L1ATBD12 3.1.2 still mention 1000 incoherent accumulations (TDS-1 heritage);
  HydroGNSS baseline is 4 ms x 250.
- DDM window covers about 11.8 us (L1) or 3.9 us (L5) in delay and 2.5 kHz in Doppler.
- Code chips (L1ATBD12 Table 3-7): GPS L1 C/A 1.023 Mcps, 1023 chips (1 ms);
  Galileo E1 B/C 1.023 Mcps, 4092 chips (4 ms); GPS L5 and Galileo E5a 10.23 Mcps,
  10230 chips (1 ms). One L1 chip = 977.5 ns, i.e. about 4.3 L1 delay pixels;
  one L5 chip = 97.75 ns, about 1.3 L5 pixels.

## Axes (L1ATBD12 Appendix B.1; PM5 A.3.2.3.1.2)

- Delay index d = 0 .. NumberOfDelayPixels-1, row 0 is the earliest delay (top of DDM).
  Delay of row d from row 0: d x CodeDelaySpacingSamplesBetweenPixels / SamplingFrequency.
- Doppler index D = -floor(N/2) .. floor((N-0.5)/2), for N = 20: -10 .. 9.
  Doppler (Hz) = D x DopplerResolution - TrackingOffsetDopplerHz.
- Tracking (specular) point:
  row_sp = TrackingOffsetDelayNs / DelayResolution - SpecularPathRangeOffset / DelayResolution
  (TrackingOffsetDelayInPixels is the first term). The offset is counted from row 0
  (a value of 64 means the 65th row). Doppler column of the tracking point:
  D - TrackingOffsetDopplerInPixels.
- FILE: TrackingOffsetDelayInPixels = 25.16 (L1/E1) and 25.48 (L5/E5), TrackingOffsetDelayNs
  5696.85 and 1923.29; TrackingOffsetDopplerHz = -64, TrackingOffsetDopplerInPixels = -0.512.
  So the specular point sits near row 25 of 52 (middle), not one quarter from the top
  as L1ATBD12 3.2.2.1 states.
- On-board DEM (GMTED2010, 5 km) keeps the reflection inside the window over land
  (PM5 5.1.4); TDS-1 style noise-box resizing is not needed (L1ATBD12 3.2.4.2).
- `SpecularPathRangeOffset` (track variable, ns) corrects the delay tracking point per DDM.

## Storage and scaling (PM5 A.3.2.3.1.2 p.71-72; L1ATBD12 3.2.4.3)

- `DDMs.nc`: `/<track>/Channel<FE>/Incoherent/DDM`, uint16, plus `Delay` (52), `Doppler` (20)
  index axes and `IntegrationMidPointTime`. FILE shape is (time, Doppler, delay).
- Each DDM is normalised so that its maximum pixel is 65535. Restore:
  counts = DDM / 65535 x DDMOutputNumericalScaling, with `DDMOutputNumericalScaling`
  from `metadata_L1_merged.nc` `Incoherent` (same track, channel and epoch).
  Without this, absolute levels are not comparable between DDMs; ratios such as
  (P - N) / N within one DDM are unaffected.
- Pixel values are raw correlator power counts (arbitrary units).
- During blackbody switching (nadir 5 s per 10 min) DDMs are missing or invalid; the
  blackbody DDMs go to separate files (PM5 A.2.4).

## Noise estimate used by L1b (L1ATBD12 3.2.4.2; PM5 A.4.3.3.3.1 p.84)

- Noise pixels: all rows from the top down to a configurable number of rows above the
  tracking point (nominal 5), plus the two top-corner triangles of size `SizeOfNoiseCorners`
  (nominal 6; FILE 10), taken from the current DDM and `NumberOfNoiseDDMs` DDMs before and
  after (FILE 5; fewer at track ends).
- `MeanNoise` = mean of these pixels; `NoiseKurtosis` = sample excess kurtosis of them.
- `NoiseRows` = number of noise rows used; if 0, `MeanNoiseHighDoppler` (row 0, first and
  last Doppler cell) replaces MeanNoise in the SNR.
- `DDMPixelValueNoise` = single pixel at 0 Hz, row 0 (MERRByS heritage, noisy).
- With row_sp near 25, the noise rows are about rows 0..19. Checked 2026-11-27 (4 DDMs, L1 and L5):
  `NoiseRows` = 20; mean of rows 0..19 of the scaled DDM is 0.985 to 1.010 of `MeanNoise` (the rest is
  corners and neighbouring DDMs); SNR from it within 0.04 dB (strong) and 0.13 dB (near 0 dB) of
  `DDMSNRAtPeakSingleDDM`. Stored max 65535 and scaled max = `DDMOutputNumericalScaling` =
  `DDMMaxPixelBounded`. `SpecularPathRangeOffset` was 0 in all four.
- Strong reflections peaked about 2 rows (L1, 450 ns) and 5.5 rows (L5, 415 ns) after row_sp, i.e. a
  similar delay in ns in both bands. To check on more tracks (tracking-point or geometry delay bias?).
- NOC PX uses its own noise box: all Doppler bins and four delay chips of the signal-free
  area (PXATBD3 3.3.1). NOC SWS signal area: 4 delay x 3 Doppler bins around the peak
  (SWSATBD21 3.4.1).

## Bounding box for the peak (L1ATBD12 3.2.2.1; PM5 A.4.2)

- `BoundingBoxDelay` (FILE 5360, ns; PM5 says ms, ATBD says microseconds, both wrong by
  magnitude) and `BoundingBoxDoppler` (FILE 2500 Hz).
- Box in pixels = size / resolution. Delay: one tenth above the tracking point (at least one
  row) and nine tenths below. Doppler: split evenly around the tracking point.
- FILE values give about 24 delay rows for L1/E1 (about 2 above, 21 below row 25), the whole
  52 rows for L5/E5, and the whole Doppler width (20 bins).
- `DDMMaxPixelBounded` = peak in the box; used for SNR, power and reflectivity.
  `ReflectionCoefficientUnbounded` uses the peak of the whole DDM.
- Provisional box sizes by target resolution (L1ATBD12 Table 3-4): 25 km 22 delay x 5 Doppler
  (L1), 12 km 11 x 3, 9 km 7 x 1, whole DDM 52 x 20.

## IEEC CX power spread ratio window (IEECATBD47 4.1.2)

- Peak = argmax over the whole DDM (not the bounded peak).
- Zone around the peak: +/-2500 Hz and +/-1995.6 ns (+/-600 m).
  For 226.44 ns and 125 Hz this is +/-8 delay and +/-20 Doppler bins, i.e. it never fits
  in Doppler for a 20-bin DDM. PM5 A.5.2 describes a 7 delay x 11 Doppler subset (CYGNSS).
- Inner core +/-250 ns x +/-1000 Hz around the peak. PSR = sum(inner) / sum(rest above noise).
  `Coherency` = PSR >= 2.
- `DDMPeakOffsetDistance` = sqrt(dDelay^2 + dDoppler^2) in pixels between peak and nominal
  specular cell; > 3 doubtful, > 13 does not cover the specular point (PM5 A.5.2.1.1.1).

## Coherent channel (PM5 A.3.2.3.1.3; IEECATBD47 3.1, 4.2.2)

- 4 ms complex samples (250 Hz), 3 lags: centre and +/- CurrentSpacingBetweenCoherentPixels.
  FILE spacing = 0 (all three lags at the same delay?), to check.
- IEEC CC integrates 10 samples to 40 ms (25 Hz); coherence flag threshold 0.6.
