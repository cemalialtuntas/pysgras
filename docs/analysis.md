# Time series and comparison with reference data

HydroGNSS observes a 25 km cell only on some days (about 13 of 61 days at mid latitudes), and an L2
table repeats the cell value for every 1 Hz point. The analysis functions therefore work on **cell
values**: one row per granule, track and EASE-Grid 2.0 cell. Time series are made for a region or a
sub-region, not for single cells.

| Step | Function |
|---|---|
| L2 SSM rows to cell values | `pysgras.filters.ssm_cells` |
| L1 reflectivity to cell values | `pysgras.analysis.l1_cells` |
| Ascending or descending pass | `pysgras.analysis.add_pass_direction` |
| Region time series | `pysgras.analysis.region_series` |
| Difference of two periods per cell | `pysgras.analysis.period_difference` |
| Nearest reference grid point of the same day | `pysgras.analysis.match_grid` |
| Cell values around stations | `pysgras.analysis.match_stations` |
| Bias, RMSD, unbiased RMSD, correlation | `pysgras.analysis.metrics`, `metrics_table` |

All functions take plain tables. They find the position in `cell_lat`/`cell_lon`, `sp_lat`/`sp_lon` or
`lat`/`lon` and the day in `date` or `time` (UTC), so HydroGNSS tables and the tables of
[`pysgras.reference`](reference-data.md) go through the same code.

## Cell values

```python
import pandas as pd
from pysgras.analysis import add_pass_direction, l1_cells
from pysgras.filters import apply_l2, ssm_cells
from pysgras import read_points

l2 = add_pass_direction(pd.read_parquet("data/products/l2_ssm"))
cells = ssm_cells(apply_l2(l2[l2["ssm"].notna()], "default"))        # soil moisture per track and cell

l1 = read_points("data/points", signal="L1", pol="LHCP")
refl = l1_cells(l1)                                                  # refl_db, n_points, snr per track and cell
```

`l1_cells` follows the cell rule of the L2 soil-moisture product (reference notes 11): L1/E1 LHCP points
of one track in one cell with the L1b `LowSNR` flag clear, mean of the linear reflectivity, in dB. Other
selections: `signal=`, `pol=`, `exclude=` (flag bits) and `min_gain=`.

**Antenna gain.** `LowSNR` removes reflections below 0.5 dB. Where the antenna gain at the specular point
is low, only strong reflections pass, so the mean reflectivity of the remaining points is too high (dry
period over Oklahoma and Kansas: median -20.7 dB at -5 to 0 dB gain, -27.5 dB above 9 dB). Use
`l1_cells(points, min_gain=5.0)` for time series and comparisons; the result also has the mean
`antenna_gain_db` of each cell. With this screen the 5-day region series of the reflectivity correlated
with SMAP at 0.90 instead of 0.65 in a test over that region (August to October 2026).

## Region time series

```python
from pysgras.analysis import region_series

s = region_series(cells, "ssm", freq="5D", origin="2026-08-01")
by_version = region_series(cells, "ssm", freq="5D", by=["product_version"], origin="2026-08-01")
```

The result has `date` (start of the step), `ssm_median`, `ssm_mean`, `ssm_q25`, `ssm_q75` and `n`, the
number of cell values in the step. Use the same `origin` for tables that are compared. `by` splits the
series, for example by processor version or by `pass_dir`.

## Comparison with reference data

```python
from pysgras.analysis import match_grid, match_stations, metrics_table
from pysgras.reference import smap, uscrn

sm = smap.read("data/reference", recommended=True)
m = match_grid(cells, sm, ["sm"], max_km=30.0).dropna(subset=["ref_sm"])
print(metrics_table(m, "ssm", "ref_sm", by=["product_version"]))

st = uscrn.read("data/reference")
ms = match_stations(cells, st, "ssm", radius_km=50.0)                # station days with nearby cell values
print(metrics_table(ms, "ssm_mean", "sm_5cm", by=["station"]))
```

`match_grid` adds the value of the nearest reference grid point of the same UTC day (`ref_sm`,
`ref_dist_km`); rows without a point within `max_km` stay empty. `match_stations` returns one row per
station day with the mean and median of the cell values within `radius_km`. `metrics` gives `n`, `bias`
(mean of x minus reference), `rmsd`, `ubrmsd` and Pearson `r`.

## Difference of two periods

```python
from pysgras.analysis import period_difference
from pysgras.plot import grid_map

d = period_difference(cells, "ssm", ("2026-08-01", "2026-09-09"), ("2026-10-01", "2026-10-31"))
grid_map(d, "diff", bbox, cmap="BrBG", vmin=-0.15, vmax=0.15)
```

Per cell: mean of each period, number of values and `diff` (second minus first). Give the grid of the
data, for example `grid="ease2-36km"` for the SMAP 36 km product.

## Maps of a period and gap filling

With two satellites a 25 km cell is seen a few times per month, so a map of a period has empty cells.
`pysgras.grid.aggregate` gives the mean and the number of values per cell, and `fill_gaps` fills the
empty cells from the observed neighbours for the display:

```python
from pysgras.grid import aggregate, fill_gaps

m = aggregate(cells, "ease2-25km", value="ssm", stats=("count", "mean"))
f = fill_gaps(m, "ssm_mean", "ease2-25km", max_cells=1, mask=land_cells)   # mask: cells that may be filled
grid_map(f, "ssm_mean", bbox)
observed = f[~f["filled"]]                                                # statistics: observed cells only
```

For several maps with one colour scale, draw each with `grid_map(..., colorbar=False)` and the same
`cmap`, `vmin` and `vmax`, then add one bar with `pysgras.plot.shared_colorbar(axes, label=...)`.
`map_panels(..., states=False, sea="#e6eff7")` draws the coast line only and a pale sea.

An empty cell gets the mean of the observed cells within `max_cells` cells, weighted by the number of
values (`count`); `db=True` averages a dB column as linear power. Filled cells are marked in `filled`
and add no information: over Australia in October 2026 a fill within one cell raised the share of land
cells on the reflectivity map from 75 % to 98 %, and the correlation with SMAP stayed the same. A finer
grid is possible (`ease2-9km`), but then most cells of a month are empty (35 % with a value in that
example). `examples/05_soil_moisture_maps.ipynb` makes month maps this way: L2 soil moisture and SMAP.
