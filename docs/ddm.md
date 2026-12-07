# Delay-Doppler maps

Notebook: `examples/03_ddm.ipynb`. Sections 1 to 3 run on the sample data; section 4 reads maps from the server
and needs an account.

## What a delay-Doppler map is

The receiver correlates the reflected signal with a copy of the transmitted code over a grid of delays and
Doppler shifts. The result is the delay-Doppler map (DDM). The HydroGNSS Level 1 product holds one map per
second, track and receiver channel, 52 delay pixels by 20 Doppler pixels. The reflectivity and the
signal-to-noise ratio of the point table are single numbers taken from this map. The map itself shows how the
surface reflects:

- Smooth water and flat wet ground reflect like a mirror. The power stays in a few pixels around the specular
  point.
- The open sea is rough. Power also arrives from the area around the specular point, later and with other
  Doppler shifts, and the map takes the shape of a horseshoe.
- Dry and rough land reflects weakly. The peak stands only a little above the noise.

The pixel spacing is fixed by the receiver configuration: 226.4 ns in delay for L1 (about a quarter of a C/A
code chip, or 68 m of path length) and 125 Hz in Doppler. PySGRAS counts the delay from the specular point,
so the reflection from the specular point is at zero and later arrivals are positive.

## Power over the noise floor

The stored maps are 16-bit numbers. With the metadata file of the granule, PySGRAS converts them to power
counts with the scaling factor of each map and takes the position of the specular point from the tracking
attributes. The usual quantity for plots is the power over the noise floor, P / N in dB. The noise floor N of
a map is the mean of its delay rows before the specular point, where no reflected power can arrive yet
(about 20 rows in the 2026 files, ending 5 rows above the specular point).

| Method of `DDMSet` | Result |
|--------------------------|------------------------------------------------------------|
| `power_db()` | P / N in dB, shape (maps, delay, Doppler); pixels without power get -30 dB |
| `normalized()` | (P - N) / N |
| `delay_ns(relative=True)` | delay of each row from the specular point, per map |
| `doppler_hz()` | Doppler axis |
| `sp_row()`, `noise_rows()` | row of the specular point and rows of the noise floor of each map |

`ddm`, `time` and `attrs` of the set hold the maps, their times and the attributes of the track group.

## Reading maps

From a `DDMs.nc` file on disk:

```python
from pysgras.missions.hydrognss import read_ddms

s = read_ddms("data/raw/HG1_L1_20261017_H00/DDMs.nc", track_id=149, channel=0,
              metadata="data/raw/HG1_L1_20261017_H00/metadata_L1_merged.nc")
pdb = s.power_db()                                   # all maps of the track
```

`channel` is the receiver front end: 0 GPS L1 LHCP, 1 L1 RHCP, 2 L5 LHCP, 3 L5 RHCP. `times` (UTC) selects the
maps nearest to the given times, within `tolerance_s` (default 0.6 s), so the times of rows of the point table
select their maps. Without `metadata` the maps stay 16-bit numbers.

From the server, in place:

```python
import pandas as pd
from pysgras.access import Granule, SFTPClient
from pysgras.config import load_settings
from pysgras.pipeline import read_remote_ddms

granule = Granule(pd.Timestamp("2026-10-17").date(), 0, 1)        # day, centre hour, satellite
with SFTPClient(load_settings()) as client:
    s, counters = read_remote_ddms(client, granule, 149, 0, times=["2026-10-17 00:41:12"])
```

The map file of a granule has 370 to 560 MB. `read_remote_ddms` reads only the maps asked for, together with
the scaling and tracking values from the metadata file. A remote read of a few maps takes about 40 s at
present, most of it for opening the two files. `counters` reports the bytes and requests of the read.

## Plotting

```python
import matplotlib.pyplot as plt
from pysgras.plot import ddm_arrays, ddm_map, shared_colorbar

arrays = ddm_arrays(s, 0)                    # pn_db, delay_us, doppler_hz of the first map
fig, axes = plt.subplots(1, 3, figsize=(10.4, 3.6), sharex=True, sharey=True, constrained_layout=True)
for ax in axes:
    ddm_map(**arrays, ax=ax, cmap="jet", vmin=0, vmax=15, colorbar=False)
shared_colorbar(axes, label="P / N (dB)")
```

`ddm_map` draws one map with its delay axis (microseconds from the specular point) and Doppler axis (kHz).
Without axis values the pixel numbers are shown. Several maps with one colour scale are drawn with
`colorbar=False` and the same limits, then `shared_colorbar` adds one bar. The bar gets an arrow when a map
exceeds the upper limit, which is common because a mirror-like reflection is far stronger than the others.

The delay waveform is the column of a map through its peak:

```python
col = arrays["pn_db"].max(axis=0).argmax()
plt.plot(arrays["delay_us"], arrays["pn_db"][:, col])
```

A mirror-like reflection rises and falls within about two code chips, the width of the code correlation. Over
the open sea the power falls slowly after the peak. Over dry land the peak is low. Notebook 01 stacks the
waveforms of one track along its path, which shows the change from land to sea.

## The maps of the sample data

`ddm/` of the sample holds three maps as NumPy files: open ocean, inland water and dry land. Each file has the
arrays `pn_db`, `delay_us` and `doppler_hz` of `ddm_arrays` and `meta`, a JSON text with the time, granule,
track, channel, position, incidence angle, SNR, reflectivity and antenna gain of the map.

```python
import json
import numpy as np

d = np.load(SAMPLE / "ddm" / "ddm_open_ocean.npz")
meta = json.loads(str(d["meta"]))
ddm_map(d["pn_db"], d["delay_us"], d["doppler_hz"])
```

Maps of your own selection are stored the same way with `numpy.savez(file, **ddm_arrays(s, i), meta=...)`.
