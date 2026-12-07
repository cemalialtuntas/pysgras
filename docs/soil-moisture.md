# Soil-moisture maps and reference data

Notebook: `examples/05_soil_moisture_maps.ipynb`. It runs on the sample data and needs no account. The numbers
of this chapter come from the run of the notebook on the HydroGNSS extracts.

The Level 2 soil-moisture product (L2 SSM) gives retrievals along the ground tracks, not a map. This chapter
makes a map of a month from it and puts the SMAP Level 3 soil moisture of the same month next to it. The steps
are the same for any region and month: extract the L2 table and fetch SMAP for that box and period, then run
the notebook with the new settings in its first cell.

| Step | Function |
|------------------------------------|--------------------------------------------------------|
| read the L2 table | `pysgras.read_table` |
| keep the retrievals of good quality | `pysgras.filters.apply_l2` |
| one value per track and 25 km cell | `pysgras.filters.ssm_cells` |
| mean of the month per cell | `pysgras.grid.aggregate` |
| SMAP cells of the same box and month | `pysgras.reference.smap.read` |
| fill small gaps for the display | `pysgras.grid.fill_gaps` |
| two maps with one colour bar | `pysgras.plot.map_panels`, `grid_map`, `shared_colorbar` |

## The Level 2 table and its quality

```python
import pysgras
from pysgras.filters import apply_l2, ssm_cells

l2 = pysgras.read_table(SAMPLE / "products" / "l2_ssm")
l2 = l2[l2["ssm"].notna()]
good = apply_l2(l2, "default")
```

One row is one retrieval at 1 Hz with its position, the soil moisture `ssm` in m3/m3 and the quality bits of the
product as named columns. `read_table` merges the columns of files of different product versions (version 3.7
has two columns more than 3.6). The presets of `apply_l2` are

| Preset | Keeps |
|------------|------------------------------------------------------------|
| `default` | soil moisture present, the problem bits of the product quality clear, retrieval made with dynamic auxiliary data, and in version 3.7 the cell quality clear |
| `strict` | as `default`, and at least 3 Level 1 LHCP points in the cell |
| `lenient` | as `default`, but also retrievals made without dynamic auxiliary data |

In the sample, `lenient` keeps 99.6 %, `default` 64.9 % and `strict` 48.4 % of the 68 315 retrievals. The
exact bits and the presets of the other products are listed in [Level 2 and Level 3
products](l2-l3.md).

## Cell values and the mean of the month

The product is defined on the 25 km EASE-Grid 2.0. The soil moisture is a cell value that the product repeats
for every 1 Hz point of a track inside a cell. `ssm_cells` keeps one row per granule, track and cell, with the
cell centre (`cell_lat`, `cell_lon`), row and column, and the number of points (`n_rows`).

```python
from pysgras.analysis import with_cells
from pysgras.grid import aggregate

ssm = ssm_cells(good)
m_ssm = aggregate(ssm.drop(columns="cell", errors="ignore").pipe(with_cells, "ease2-25km"), "ease2-25km",
                  value="ssm", stats=("count", "mean")).rename(columns={"ssm_mean": "ssm"})
```

In the sample, 44 305 retrievals give 13 991 cell values and 6 927 cells with a value in October. Most cells
have one to three values in the month: with two satellites a 25 km cell is seen a few times per month.

## SMAP Level 3

```python
from pysgras.reference import smap

sm = smap.read(SAMPLE / "reference", product="SPL3SMP", start="2026-10-01", end="2026-10-31",
               recommended=True)
m_smap = aggregate(with_cells(sm, "ease2-36km"), "ease2-36km", value="sm",
                   stats=("count", "mean")).rename(columns={"sm_mean": "sm"})
```

`smap.read` reads the table written by `pysgras ref smap` (one file per day, 36 km cells with date, position and
soil moisture `sm`). `recommended=True` keeps the cells that the SMAP quality flag recommends. The cut of the
sample holds 62 422 cell values on 30 days, 5 209 cells with a value in the month. How SMAP, USCRN and ERA5-Land
data are fetched for another box and period is described in [Reference data](reference-data.md).

## Maps

A month map of the 25 km grid has empty land cells. `fill_gaps` fills an empty cell with the mean of the
observed cells within `max_cells` cells, weighted by their number of values, and marks it in the column
`filled`. The fill is for the display and adds no information. `mask` names the cells that may be filled; the
notebook takes the 25 km cells with a SMAP cell within 30 km, so that the fill does not run into the sea.

```python
from pysgras.analysis import match_grid
from pysgras.grid import fill_gaps, get_grid
from pysgras.plot import grid_map, map_panels, shared_colorbar

g = get_grid("ease2-25km")
cells = g.cells_in_bbox(BBOX)
lon, lat = g.cell_center(cells)
day = pd.Timestamp("2026-10-01")                     # month means are matched in space only
near = match_grid(pd.DataFrame({"cell": cells, "lat": lat, "lon": lon, "date": day}),
                  m_smap.assign(date=day), ["sm"], max_km=30.0)
land = near.loc[near["ref_sm"].notna(), "cell"].to_numpy()
f_ssm = fill_gaps(m_ssm, "ssm", g, max_cells=1, mask=land)

fig, (a, b) = map_panels(BBOX, ncols=2, figsize=(10.6, 4.0), states=False, sea="#e6eff7")
scale = {"cmap": "YlGnBu", "vmin": 0.0, "vmax": 0.4, "colorbar": False}
grid_map(f_ssm, "ssm", BBOX, ax=a, **scale)
grid_map(m_smap, "sm", BBOX, grid="ease2-36km", ax=b, **scale)
shared_colorbar([a, b], label="Soil moisture (m$^3$ m$^{-3}$)", shrink=0.85)
pysgras.sample.mark(fig)
```

In the sample, 6 927 of the 11 198 land cells of the box were observed in the month and 3 494 were filled for the
display. Both maps show the same pattern: wet in the south-east, dry in the interior and in the west.
Statistics must use the observed cells only, `f_ssm[~f_ssm["filled"]]`. The comparison of such tables cell by
cell, with bias, unbiased RMSD and correlation, is described in [Time series and comparisons](analysis.md).
