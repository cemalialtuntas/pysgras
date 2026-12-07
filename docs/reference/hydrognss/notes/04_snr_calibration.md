# 04 SNR, received power, antenna temperature, reflectivity, sigma0

Sources: L1ATBD12 3.2.4 to 3.2.7, 3.3; PM5 A.4.3.3.3.1 (p.83-88), A.5.1; PXATBD3 3.3;
SWSATBD21 3.4.1; FILE; DATA.

## SNR (`DDMSNRAtPeakSingleDDM`, dB)

- Definition (PM5 p.85, L1ATBD12 eq. 3-40): SNR = 10 log10(P / N - 1), the uncompensated SNR.
  P = `DDMMaxPixelBounded` (peak of a single DDM inside the bounding box, no averaging),
  N = `MeanNoise` (or `MeanNoiseHighDoppler` when `NoiseRows` = 0).
- Processors up to L1OP 1.0.8 used the peak of the whole DDM; later versions use the
  bounded peak (L1ATBD12 3.2.2.1, 3.2.4.3).
- The loss-compensated form (eq. 3-39) uses Ls/Ln (measured 1.3 for L1); the stored SNR assumes
  equal losses so values match TDS-1.
- Consequence: P / N - 1 <= 0 gives NaN or -inf; with pure noise the bounded maximum of about
  24 x 20 pixels is above the mean, so the SNR floor is a few dB below 0 (DATA: L1 LHCP median
  -6.0 dB, 5th percentile -8.1 dB).
- NOC PX computes its own unbiased SNR, (Psignal - Pnoise) / Pnoise, with its own noise box
  (PXATBD3 3.3.1). NOC SWS uses the mean over a 4 x 3 pixel area around the peak
  (SWSATBD21 3.4.1) and requires SNR > 2.2 dB for wind retrieval.

## Received power (L1ATBD12 3.2.4.2 to 3.2.4.7)

- N* = k B (Tant + Trx) Gsys / Ln; blackbody: NL* = k B (TL + Trx) Gsys / Ln.
- Gsys from the blackbody: Gsys = NL* Ln / (k B (TL + Trx)); Trx from Friis cascade and
  pre-launch NF(T) and G(T) fits of the LNA (Table 3-5: L1 NF = 0.00449 T + 0.903 dB,
  G = -0.0230 T + 30.87 dB; L5 0.00451 T + 0.784, -0.0297 T + 30.76).
- Gain corrections between blackbody and measurement: LNA temperature (eq. 3-52) and AGC
  setting (eq. 3-49 to 3-51, swAGC, coarse/fine IF lookup Table 3-6).
- Signal at reference point PrS = (P* Ls - N* Ln) / (Gsys dG); at antenna port Pr = PrS / Gc1.
- `MeasuredReflectedSignalPower` (PM5 unit dBW; FILE attribute dB).
- `SystemGainBBNadir` falls back to the external reference gain, then to a fixed estimate;
  the fallback sets `SystemGainSourceFlagNadir` = 1 and, per PM5, `LowOverallQuality`.

## Antenna temperature (`AntennaTemperatureNadir`)

- Definition (L1ATBD12 3.2.4.8 eq. 3-56/3-57; PM5 p.87): nadir antenna noise temperature from
  the DDM noise (`MeanNoise`) and the last nadir blackbody set:
  Tant = N* (TL + Trx,L) / (NL* dG) - Trx,R.
- Unit: Kelvin (PM5 p.87). FILE attribute says dB, which is wrong. `RxTemperatureNadir`
  and `AntennaTemperatureExternalReference` are in K (FILE agrees).
- It measures total noise power entering the antenna (Earth brightness plus any RFI), so it is a
  direct RFI and noise-floor indicator. Türkiye August 2026 median 935 K, high for
  a nadir L-band antenna (Earth about 250-300 K); RFI or a calibration offset is possible.
- Can be validated over Dome-C (stable target), `AntennaTemperatureExternalReference`.

## EIRP

- CM1 (L1ATBD12 3.2.5.1): modelled, published or learnt Tx power and pattern, with nominal yaw.
- CM2 (NOC, PXATBD3): a posteriori ocean calibration, TEC (transmitter) and REC (receiver)
  look-up tables, 2 month learning window, updated every 30 days. Nominal EIRP 29.7 dBW (GPS),
  30.2 dBW (Galileo) on L1/E1.
- CM3 (L1ATBD12 3.3.3): direct signal via zenith antenna and ZSR (zenith-to-specular ratio)
  per GNSS block. Not available for L5/E5 (direct L5 not tracked for calibration).
- Best values (`EIRP`, `ReflectionCoefficientAtSP`, `Sigma0`) (L1ATBD12 3.2.7): CM3 for
  L1/E1 (LHCP and RHCP), CM1 for L5/E5a. May change after commissioning.
- Unit: PM5 says dBW. FILE attribute says dBm. DATA medians: GPS L1 32.5, Galileo E1 31.4,
  GPS L5 27.2, Galileo E5 24.7, consistent with dBW (dBm would be about 30 dB higher).

## Reflectivity (`ReflectionCoefficientAtSP`, dB) (L1ATBD12 3.2.6.1 eq. 3-60)

Pr = Gamma lambda^2 Gt Gr Pt / ((4 pi)^2 (Rr + Rt)^2), coherent (specular) model.
Gr is the nadir antenna gain towards the SP including input cable.
`ReflectionCoefficientAtSP_CM1/_CM3` (L1b) and `_CM2` (PX). PM5 A.5.1: CM2 values in
"dB (arbitrary offset)" and NaN over land or when CA/RFI flags are set.

## Sigma0 (`Sigma0`) (L1ATBD12 3.2.6.2 eq. 3-61, 3-62)

Pr = sigma0 lambda^2 Gt Gr Pt As / ((4 pi)^3 Rr^2 Rt^2), incoherent model.
As = area of the first iso-delay ellipse (one chip beyond the SP):
As = pi / sin(eps) x (Rr Rt Tc c / (Rr + Rt)), eps = 90 deg - incidence.
`Sigma0Area` (m2) stores As. PM5 unit m2/m2; FILE attribute dB.

## Uncertainty budget (L1ATBD12 Table 4-2)

Reflectivity requirement 1 dB (goal 0.6 dB): reflected power 0.73 dB rss, incident power
0.73 dB rss. Validation against E2ES within 0.5 dB rms with SNR < -5 dB removed.
