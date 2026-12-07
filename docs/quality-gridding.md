# Quality screening and gridding

Notebook: `examples/04_quality_and_gridding.ipynb`. It runs on the sample data (folder `points_l1_lhcp`, the GPS
L1 LHCP points of October 2026 over Australia) and needs no account. The numbers of this chapter come from
the run of the notebook on the HydroGNSS extracts.

Not every specular point is usable. The reflection can be too weak, the direct signal can leak into the map,
or the antenna gain towards the specular point can be low. The Level 1 product marks such cases with quality
flags. This chapter shows how PySGRAS handles the flags, how the presets screen the point table, and how the
points are reduced to cells of the EASE-Grid 2.0.

## Quality flags

The reader packs the flags of the product into one integer column, `qflags`, with one bit per flag. The bit
order is part of the stored table format: new flags are added at the end and never reordered.

| Flag | Source | Meaning |
|----------------------------------|------------|------------------------------------------------------------|
| `low_quality` | L1b | overall quality flag of the product |
| `low_snr` | L1b | SNR below the threshold of the file (0.5 dB in the 2026 files) |
| `very_low_snr` | L1b | SNR below the second threshold (-5 dB) |
| `direct_signal_in_ddm` | L1b | the direct signal falls into the map |
| `high_noise_kurtosis` | L1b | noise of the map not Gaussian |
| `low_agsp` | L1b | low antenna gain towards the specular point (threshold 0 dB) |
| `rfi` | L1b | radio-frequency interference |
| `px_rfi`, `px_correlator_anomaly`, `px_qc_fail` | L1B-PX | interference, correlator anomaly and failed quality check of the L1B-PX processor |
| `px_sea_ice` | L1B-PX | sea ice; describes the surface and is not removed by the presets |
| `psr_bad` | L1B-CX | quality flag of the coherence product |
| `gain_estimate` | L1b | system gain estimated without blackbody or external gain |

The thresholds of the L1b flags are attributes of each file; the reader stores them with the table
(`pysgras.io.read_granule_attrs`). The L1B-PX values cover GPS L1 LHCP over the sea only in the current
products.

```python
from pysgras.missions.hydrognss import flags

q = sp["qflags"].to_numpy()
bits = flags.decode(q)                              # one boolean array per flag
weak = flags.any_set(q, ["low_snr", "very_low_snr"])
mask = flags.mask_of(["rfi", "px_rfi"])             # bit mask for your own tests
```

Over the sea most single-second reflections are below 0.5 dB SNR. In the sample, `low_snr` is set on 48 % of
the land points and on 85 % of the sea points. That is why the track figures of the quick start use no
screening.

## Presets

A preset is a set of criteria: flags that reject a point, a smallest SNR, a largest incidence angle, columns
that must have a value, and upper limits of other columns. The Level 1 presets are

| Preset | Rejects the flags | Further criteria | For |
|----------------|----------------------------------------------------|--------------------------------------------|----------------------------|
| `none` | | | no screening |
| `default` | `low_quality`, `very_low_snr`, `direct_signal_in_ddm`, `rfi`, `px_rfi`, `px_correlator_anomaly` | incidence angle up to 65 degrees, `reflectivity` finite | the L1b reflectivity |
| `lenient` | `very_low_snr`, `direct_signal_in_ddm`, `low_agsp`, `px_rfi`, `px_correlator_anomaly` | as `default` | the L1b reflectivity, keeping points that only the SNR-related flags reject |
| `px` | as `default` and `px_qc_fail` | `reflectivity_px` finite | the observables of the L1B-PX processor |
| `coherence` | `very_low_snr`, `direct_signal_in_ddm`, `px_rfi`, `px_correlator_anomaly`, `psr_bad` | `coherence` finite, peak of the map within 3 pixels of the specular point | the coherence value |

```python
from pysgras.filters import quality, QualityCriteria

good = quality.apply(sp, "default")               # points that pass
quality.report(sp, "default")                     # rejected points per criterion and in total
mine = QualityCriteria(exclude_flags=("very_low_snr", "rfi"), snr_min=1.0, inc_angle_max=50.0,
                       require=("reflectivity",))
good = quality.apply(sp, mine)
```

`report` lists each criterion with the number and share of the points it rejects; a point can fail several
criteria, and the last row gives the total. In the sample, `default` keeps 76 % of the land points and 61 %
of the sea points. The Level 2 products have their own presets ([Level 2 and Level 3 products](l2-l3.md)).

## Antenna gain

The antenna gain towards the specular point changes from track to track. Where the gain is low, only strong
reflections stay above the SNR threshold, so the points that remain have a higher reflectivity than the
surface as a whole. In the sample, the median reflectivity over land of the points that pass `default` with
`low_snr` clear is -18.6 dB at a gain of 0 dB or less and -25.1 dB at a gain between 9 and 15 dB. For time
series and maps of the reflectivity, keep the points above a gain limit (`min_gain` of `l1_cells`, 5 dB in the
notebook).

## EASE-Grid 2.0

The EASE-Grid 2.0 (EPSG:6933) is a global equal-area grid. The HydroGNSS Level 2 and Level 3 products use the
25 km grid, SMAP the 36 km and 9 km grids. PySGRAS has the grids `ease2-36km`, `ease2-25km`, `ease2-9km`,
`ease2-3km` and `ease2-1km`. A cell is named by one number, `row * ncols + col`, with rows counted from the
north and columns from 180 degrees west.

```python
import numpy as np
from pysgras.grid import get_grid

g = get_grid("ease2-25km")                         # 584 rows x 1388 columns, 25.03 km
cell = g.cell_id(np.array([133.88]), np.array([-23.70]))
lon, lat = g.cell_center(cell)
cells = g.cells_in_bbox((112.0, -44.0, 154.0, -10.0))
```

`cell_id` returns -1 for points outside the grid. `rowcol`, `window` and `lonlat_to_rowcol` convert between
cell numbers, rows and columns. `pysgras.analysis.with_cells(df, grid)` adds the column `cell` to any table with
positions.

## Cell values and maps

A track crosses a 25 km cell in a few seconds, so one pass gives several points per cell. The analysis works on
cell values: one value per granule, track and cell. `l1_cells` follows the rule of the Level 2 soil-moisture
product: the points of one track inside one cell with `low_snr` clear, the mean of the linear reflectivity,
given in dB (`refl_db`), with the number of points, mean SNR, incidence angle, antenna gain and time.

```python
import numpy as np
from pysgras.analysis import l1_cells
from pysgras.grid import aggregate
from pysgras.plot import grid_map, map_panels

cells = l1_cells(land, grid="ease2-25km", min_gain=5.0)
month = aggregate(cells.assign(lin=10 ** (cells["refl_db"] / 10)), "ease2-25km", value="lin",
                  stats=("count", "mean"))
month["refl_db"] = 10 * np.log10(month["lin_mean"])

fig, axes = map_panels(BBOX, sea="#e6eff7", states=False)
grid_map(month, "refl_db", BBOX, grid="ease2-25km", ax=axes[0], cmap="jet", label="Reflectivity (dB)")
```

`aggregate` gives per cell the statistics of `stats` (`count`, `mean`, `median`, `std` and others of pandas)
and the cell centre; `by` keeps groups apart, for example satellites. Without `value` it counts the points.
`grid_map` draws the cells with their true edges; `to_array` gives a dense array of one column over a box. In
the sample, 155 803 land points give 19 159 cell values and 9 298 cells with a value in the month. The
reflectivity map is not a soil-moisture map: flat and smooth ground, salt lakes and inland water are bright,
rough or vegetated ground is dark.

Empty cells of a map can be filled from their neighbours for the display ([Time series and
comparisons](analysis.md)).

## Coverage and revisit

```python
from pysgras.analysis import coverage, revisit
from pysgras.filters import AOI

target = coverage.target_cells("ease2-25km", AOI.from_bbox(BBOX, "box"))
cov = coverage.cumulative_coverage(sp, "ease2-25km", cells=target, freq="1D", start="2026-10-01")
coverage.days_to_fraction(cov, (0.5, 0.9))        # days until 50 % and 90 % of the cells were seen
visits = revisit.revisit_stats(sp, "ease2-25km")  # visits and time between visits per cell
```

`cumulative_coverage` gives the share of the target cells seen at least once since the first day.
`revisit_stats` counts the visits of each cell and the time between them; points of one pass within 30 minutes
(`min_gap`) count as one visit. `coverage.density` counts the points per cell. In the sample, half of the
24 624 cells of the box were seen after 5 days and 90 % after 19 days; a cell was seen 4 times in the month
(median), with a median of 120 hours between visits. On a finer grid most cells of a month stay empty; on the
36 km grid the cells fill faster.
