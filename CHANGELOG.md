# Changelog

## [1.0.0] - 2026-12-08

First public release: the repository is public, the package is installed from PyPI with
`pip install pysgras`, the sample data archives are on Zenodo.

### Added
- The synthetic sample archive is published on Zenodo (doi:10.5281/zenodo.24955540); `pysgras sample` downloads
  and checks it without further arguments (`pysgras.sample.URL`, `SHA256`, `DOI`).
- The archive with HydroGNSS extracts is in a restricted Zenodo record (doi:10.5281/zenodo.24956054,
  `pysgras.sample.REAL_DOI`); access on request to users who accept the ESA terms.
- User Manual, part 1 (structure and tools). The MkDocs pages follow the order of the example notebooks in three
  parts (getting started, guide, reference). The Python API pages are generated from the docstrings with
  mkdocstrings. `tools/cli_reference.py` writes the command-line page from the `--help` text of every command
  (`--check` for CI). `tools/build_manual.py` builds the PDF manual from the same pages with Pandoc and XeLaTeX,
  with a cover page from `docs/manual/cover.yaml`. The `docs` extra installs MkDocs, Material and mkdocstrings
  (MkDocs below 2, pymdown-extensions below 12, which the current mkdocstrings cannot use).
- User Manual, part 2: introduction, installation (optional parts, check of the installation), sample data (the
  two archives, their content, the acceptance step, use in Python, SMAP citation), configuration (all keys and
  environment variables, accounts, network) and development pages; short import paths in all pages.
- User Manual, part 3: the guide chapters in the order of the example notebooks (quick start, server access and
  extraction, delay-Doppler maps, quality screening and gridding, soil-moisture maps), and the outputs and
  troubleshooting pages (output folders and formats, manifest, exit codes, common messages and their remedies).
- Help text for every option of the `pysgras` command, with formats and defaults; the command list of
  `pysgras --help` is shown as `<command>`. Docstrings for the public constants. `SFTPClient` is listed in the API
  reference (it is still loaded only on first use).
- User Manual diagrams (`tools/make_manual_figures.py`, SVG for the web pages and PDF for the PDF manual in
  `docs/assets/manual/`): the parts of the package and the flow of data, the steps of a Level 1 extraction,
  reading a remote file through the block cache, and the tables of the analysis. Workflow overview page.
- `tools/make_synthetic_sample.py` builds the synthetic sample archive: simulated Level 1 and Level 2 product
  files of October 2026 over Australia (coasts and lakes of Natural Earth), read by `run_extract` and
  `run_product_extract` into the tables, one granule kept as raw files with the delay-Doppler maps of one track,
  three stored maps and the SMAP cut. Simulated values are kept to the second decimal and the simulated files
  are compressed.
  The simulated sea reflects less than the land (-27 dB against about -21 dB), so a track shows a step at a
  coast; the invented soil moisture is about 0.15 m3/m3 on average.
- Two kinds of sample archive with the same layout. The manifest of an archive says `synthetic` (invented
  values of `pysgras.testing`) or `real` (extracts of HydroGNSS products). `pysgras sample` installs a synthetic
  archive into `data/sample`. An archive with HydroGNSS data is installed only after the ESA terms are accepted
  (`pysgras sample --from FILE.zip --accept-esa-terms`, a question on a terminal, or `accept_terms=True` in
  Python) and goes to `data/sample-real`; the acceptance is noted in the folder. `pysgras.sample.path()` returns
  the real sample when both are installed (`kind=` selects one), `pysgras.sample.kind()` and `notice()` tell what
  a sample holds, and `pysgras sample --info` shows it.
  The example notebooks print the notice of the sample they run on, and `pysgras.sample.mark(fig)` writes
  "synthetic sample data" on a figure made from a synthetic sample.
- `pysgras.testing`: functions that write small synthetic files with the layout of the HydroGNSS products
  (Level 1 metadata, coherent channel, delay-Doppler maps, Level 1a calibration, Level 2 SSM, FT and SI, Level 3
  SSM). They need no account and no data; the tests of the package use them.
  `simulate_points` gives an invented Level 1 point table (two satellites on a circular orbit, an invented
  surface or one given by the caller) and `write_l1_file` writes the points of a granule as a Level 1 metadata
  file that `read_l1` reads back. Simulated data carry the product version `synthetic-1`.
  `simulate_ssm` and `write_l2_ssm_file` do the same for Level 2 soil moisture, `simulate_ddms` and
  `write_ddm_file` for delay-Doppler maps (a short peak over inland water, a delay tail over land, a horseshoe
  over the sea; the peak stands over the noise floor by the SNR of the point).
- Short import paths: the subpackages export their public names (`from pysgras.grid import aggregate, get_grid`,
  `from pysgras.filters import AOI`, `from pysgras.plot import grid_map`, `from pysgras.missions.hydrognss import
  read_l1, read_l2, read_l3, read_ddms`, `from pysgras.access import SFTPClient`, `from pysgras.pipeline import
  run_extract`, `from pysgras.analysis import join_l2`). The long module paths keep working. Every module has an
  `__all__` with its public names. The example notebooks use the short paths.
- `read_l1` is the name of the Level 1 reader; `read_l1_metadata` stays as its earlier name.
- Version of the stored table format: `pysgras.SCHEMA_VERSION` (`1.0`). Every Parquet file written by the
  package (point tables, product tables, reference tables, command outputs) carries it and the package version in
  its metadata; `pysgras.read_schema_version(path)` returns it. Tables written by older versions read as before;
  a table of a newer format gives a warning. New `pysgras.write_table(df, path)` writes one table to one file.
- Every `bbox` argument (readers, track index query, grid window, map functions, reference data) also accepts an
  `AOI` object; `pysgras.filters.spatial.as_bbox` does the conversion.
- `pysgras sample` installs the sample data set of the examples (download or `--from` a local zip, SHA-256 and
  file-list check, `--info`, `--dest`, `--force`); `pysgras.sample.path()` finds the installed folder
  (`PYSGRAS_SAMPLE`, then `data/sample` in the working folder and its parents). `tools/make_sample_zip.py` packs
  the folder with a `MANIFEST.json`. The example notebooks use `pysgras.sample.path()`.
- `pysgras.plot.maps.tracks` colours the specular points by a column of float values (reflectivity, SNR, ...)
  with a colour map, limits and a colour bar; class columns keep one colour and legend entry per class.
- `pysgras.plot.maps.map_axes`: one map axis inside an existing figure, for figures that mix maps and other
  plots. `map_axes` and `map_panels` take `sea=` (a colour that fills the sea behind the data).
- `pysgras.plot.ddm`: `ddm_map` draws one delay-Doppler map on an axis (delay and Doppler axes, colour limits,
  optional colour bar) and `ddm_arrays` takes the plot arrays of one map from a `DDMSet`. New
  `DDMSet.power_db()`: power over the noise floor in dB.
- `pysgras.plot.maps.grid_map(..., colorbar=False)` and `shared_colorbar(axes, label)`: several maps with one
  colour scale and one colour bar.
- Logo and banner in `docs/assets/` (light and dark versions, transparent background), shown at the top of the
  README.
- `tools/make_sample.py` builds the sample data set of the examples from local extraction folders.
- `tools/make_sample_raw.py` writes reduced copies of one raw L1 granule for the sample data: the metadata
  file with the root datasets and the tracks crossing a box, the DDM file with chosen tracks. Read in place on
  the server; the dimension-scale links are attached again inside the copy.
- `examples/01_quick_start.ipynb`: the point table, ground tracks of one day and one track across the coast,
  the same granule read from the reduced raw file of the sample, delay-Doppler maps along the track.
- `examples/02_access_and_extraction.ipynb`: settings, server layout, remote file inspection, track index,
  extraction of L1 points and L2 soil moisture, join and filtered reading; the server steps are skipped
  without an account.
- `examples/03_ddm.ipynb`: delay-Doppler maps of three surfaces, delay waveforms, reading maps from the server.
- `examples/04_quality_and_gridding.ipynb`: quality flags, presets, antenna gain, EASE-Grid 2.0 cell values,
  coverage and revisit on the sample data.
- `examples/05_soil_moisture_maps.ipynb`: month maps of the L2 soil moisture and SMAP L3 over Australia from the
  sample data (replaces `07_maps_australia.ipynb` and its configuration file).

### Changed
- User Manual tools: the command page is written at 80 columns with options in code style; the PDF uses a
  smaller code font.
- Package metadata for the first public release: development status "Production/Stable", Python 3.13, project
  addresses (documentation, changelog, issues); README rewritten for installation from PyPI; the manual says
  where code, packages and sample data are published (GitHub, PyPI, Zenodo); `pysgras.ancillary` is marked
  experimental.
- Workflows: CI on Linux, Windows and macOS with Python 3.10 and 3.13 (lint, tests with coverage), checks of
  the command page and the web manual, the five notebooks on the synthetic sample once its address is set;
  the web manual on GitHub Pages; releases from a tag `vX.Y.Z` (tests, package, PDF manual, PyPI, GitHub
  release), with a rehearsal on TestPyPI when started by hand.
- README images linked inside the repository (shown by GitHub also while the repository is private); the PyPI
  description gets their full addresses when the package is built. Logo and favicon in the web manual.
- PDF manual: line breaks inside long inline code (paths, addresses, long names), column widths of every
  table from the Markdown source, links to other pages as plain text.
- `pysgras calib` names the paths that do not exist instead of ending with an error trace.
- Tests: a stand-in for the SFTP library serves a local folder as the server, so the SFTP client, the remote
  jobs, the download mode and the server commands are tested without a network; tests of the commands on local
  files. Coverage of `src` is above 80 % and the test run with coverage fails below that. The `dev` extra installs
  matplotlib, cartopy, rasterio and zarr, so the plot and raster tests also run in CI.
- Optional arguments are keyword-only in `read_points`, `write_points`, `read_l1`, `read_l2`, `read_l3`,
  `read_coherent`, `read_ddms`, `read_remote_ddms`, `run_extract`, `run_index`, `run_product_extract`,
  `reference.smap.fetch`, `grid_map`, `tracks` and `ddm_map` (the leading arguments stay positional).
- The full name, Python Spaceborne GNSS-R Analysis Software, is used everywhere as the short description: cover
  of the PDF manual, package summary on PyPI, web manual, help text of the `pysgras` command.

### Removed
- `docs/roadmap.md` (internal planning notes) left the repository.
- The optional parts `ddm` (zarr) and `fast` (numba): no module used them.
- The first five example notebooks (Iberia, server access needed). Their content moves into the new
  examples 02 and 04.

## [0.4.0] - 2026-12-01 (internal release, private repository)

### Added
- `pysgras.reference` and `pysgras ref`: reference data for an AOI and period, cut to the bounding box and
  stored as Parquet. Sources: `smap` (SMAP L3 soil moisture, `SPL3SMP_E` 9 km or `SPL3SMP` 36 km, through
  `earthaccess`; one file per day, resumable; `--max-gb` and `--size-only` guard against large downloads;
  global files deleted after the cut), `uscrn` (USCRN daily station files with soil moisture at 5 to 100 cm
  and rainfall; no account) and `era5land` (ERA5-Land daily total precipitation from the 00 UTC fields of
  the hourly CDS data set, through `cdsapi`). Each source is one module with `fetch` and `read`.
- Settings `[earthdata] user, password` and `[cds] key, url` in `pysgras.toml` (and `PYSGRAS_EARTHDATA_*`,
  `PYSGRAS_CDS_*`); both secrets are masked by `pysgras config`. New optional dependency group
  `reference` (`earthaccess`, `cdsapi`), included in `all`.
- Docs page `reference-data.md`.
- `pysgras.analysis.timeseries`: `l1_cells` (L1 reflectivity per track and EASE-Grid 2.0 cell with the cell
  rule of the L2 soil-moisture product), `add_pass_direction` (ascending or descending), `region_series`
  (median, mean, quartiles and count per time step, optional groups, common `origin`), `period_difference`
  (per-cell means of two periods and their difference, ready for `plot.maps.grid_map`).
- `pysgras.analysis.collocate`: `match_grid` (nearest reference grid point of the same UTC day),
  `match_stations` (cell values around stations), `metrics` and `metrics_table` (n, bias, RMSD, unbiased
  RMSD, Pearson r). Docs page `analysis.md`.
- `pysgras.read_table` (`pysgras.io.read_table`): reads a table folder with the columns of all its files.
  `pandas.read_parquet` takes the columns of the first file, so the two extra columns of L2 SSM 3.7
  (`l1_low_quality`, `n_sp_l5`) were lost without a message when a folder also held 3.6 files, and the
  `default` preset then skipped its 3.7 criterion. `pysgras join` now reads its tables this way.
- `pysgras.plot.maps.map_panels` (several map axes, with or without a cartopy base map) and `points`
  (station markers); `grid_map` accepts these axes.
- `pysgras.grid.aggregate.fill_gaps`: fills the empty cells of a per-cell table from the observed cells within
  a number of cells (mean weighted by the number of values, optional dB averaging as linear power, optional
  mask of cells that may be filled); filled cells are marked. For maps only.
- `examples/07_maps_australia.ipynb` with `examples/maps_australia.toml`: month maps of the L1 reflectivity,
  the L2 soil moisture and SMAP L3 over Australia (October 2026) and their comparison.

### Changed
- L2 SSM preset `default` (and `strict`) now also excludes retrievals made without dynamic auxiliary data
  (SSMQuality bit 17, `aux_no_dynamic`); the new preset `lenient` is the former `default`. Reason: the
  product documentation rates these retrievals as lower quality, and against SMAP L3 over Oklahoma and
  Kansas they had a correlation of 0.10 against 0.46 for the others (reference notes 09 A68). On the sample
  granule HG1 2026-08-01 H06 `default` now keeps 773 instead of 3238 rows.
- `analysis.timeseries.l1_cells`: new `min_gain` (smallest antenna gain at the specular point) and output
  column `antenna_gain_db`. At low gain the `LowSNR` threshold biases the remaining reflectivity high
  (notes 09 A69); `min_gain=None` keeps the former behaviour.
- `reference.smap.fetch` remembers the days without a file on the server (`*.missing` markers), so a
  complete period needs no login and no search at the next run; `force` checks them again.

## [0.3.0] - 2026-12-01 (internal release, private repository)

### Added
- `extract --product` for L2 products skips granules outside the AOI without a download when the L1 track
  index of the granule is complete (`pipeline.products.outside_aoi`; count `skipped_index`, marked empty in the
  manifest; not applied to the 25 Hz SI table; `--no-index` disables it). On 30 mirrored L2 files and 60
  random boxes no granule with rows inside a box was skipped (906 of 1800 cases skipped).
- Level 2 reader (`pysgras.missions.hydrognss.l2.read_l2`) for L2OP-SSM and L2OP-FT: one table per
  product with shared key columns (`KEY_COLUMNS`: time, granule, satellite, track, specular point
  position, product and L1 versions) so that L2 rows join with L1 points. Fill values become missing,
  coded values become labels (FT state), the SSMQuality word is decoded into boolean columns, soil
  moisture is given in m3/m3. Product detected from the file name or root attributes; varmap chosen by
  the L2 processor version through `varmaps/l2_registry.yaml` (SSM 3.4/3.6 -> v1, 3.7 -> v2; FT v6.x).
  `drop_empty=True` removes rows without retrieval. Synthetic and real-data tests (`data/samples`).
- L2 readers for L2OP_SI (tables `low`, 1 Hz incoherent, and `high`, 25 Hz coherent; `table=`), L2OP-FB
  and L2OP_SWS (track level, or one row per receiver channel with `channels=True`). Varmaps by version:
  SI 3.1.x -> v1 (warning: quality flags all bad or empty, invalid coherent positions dropped), 4.0.x -> v2
  (coherent quality flag); FB v.1.6 -> v1 (Quality_Flag 0 = good, following the data, percentages kept),
  v.2.x -> v2 (coded flags). Derived columns `water_good` (SI water flag where quality is good),
  `agb_valid` (FB), `sea_ice_qc` (SWS sea ice where QC passes). GNSS constellation and PRN from the
  track attributes (SI). Variables of length 0 in a track become missing (`stats['empty_vars']`); known
  version issues in `stats['warnings']`.
- L3 readers (`pysgras.missions.hydrognss.l3.read_l3`, registry `varmaps/l3_registry.yaml`): L3OP-SSM as a
  cell table with EASE-Grid 2.0 25 km row, column and cell centre (`as_map=True`: xarray Dataset on the grid
  crop); L3OP-FT as an xarray Dataset on EASE-Grid 2.0 North with 2D lat/lon and the QualityFlag bit fields;
  L3OP-FB as an xarray Dataset on the global grid (flags numeric: their codes are undocumented and differ
  from L2 FB). Coded grids keep numeric codes with CF
  flag attributes; `bbox` crops grids to the smallest window. Time window and L3 id in the attributes.
- xarray is now a core dependency (was in the `ddm` extra).
- L2/L3 in the command line and pipeline (`pysgras.pipeline.products`): `--product l2-ssm | l2-ft | l2-si |
  l2-fb | l2-sws | l3-ssm | l3-ft | l3-fb` for `inventory`, `read` and `extract`; `mirror --kinds l2 | l3 |
  l2-ssm ...`. Files are downloaded into the mirror (product granule folders `HG1_L2-SSM_..._H06`, L3 folders
  `L3-FT_yyyymmdd`, `L3-FB_yyyymm`) and read locally. `extract` writes Parquet tables (L2, L3 SSM) or one
  NetCDF per file (L3 FT, FB), drops rows without retrieval unless `--keep-empty`, supports `--table`,
  `--per-channel`, `--mode local` and `--force`, and keeps a manifest per table. `L3Item` and
  `l3_items_between` in the catalog; exact L2/L3 file name patterns (L3 FB test copies ignored).
  Docs page `l2-l3.md`.
- `pysgras.analysis.join` (`join_l2`, `join_products`, `granule_key`) and `pysgras join`: add L2 product
  columns to L1 points (or the 25 Hz coherent table) on satellite, granule key, track and time, exact or
  with a time tolerance; prefixed columns plus `<prefix>matched` and `<prefix>dist_km`. Real-data test:
  all L2 rows of HG1 2026-08-01 H06 (SSM, FT, SI, FB, SWS) find their L1 epoch at the same position.
- `tools/l1_l2_consistency.py` and `notes/11_l1_l2_consistency.md`: L1 vs L2 on HG1 2026-08-01 H06 and 2026-06-15 H06
  (rows, positions, FT flags = L1b LHCP flags, SI peak offset = L1 LHCP, SI 25 Hz = L1 coherent channel 0, SWS sea
  ice = PX flag, SWS QC within PX QC, SSM cell reflectivity = mean of L1 LHCP points with LowSNR = 0).
- L2 quality presets (`pysgras.filters.l2quality`: `apply_l2`, `report_l2`, `L2_PRESETS`, `infer_table`) for
  SSM (default, strict), FT, SI low and high, FB and SWS (wind, sea_ice); criteria on named columns; a missing
  column skips a "must not be set" criterion and rejects every row for the others (warning). `ssm_cells`
  reduces L2 SSM point rows to one row per track and 25 km cell. `pysgras read --product ... --quality`.
- Reference notes: `notes/10_l2_inventory.md` (server layout, coverage, sizes, processor versions and
  variable structure of all L2/L3 products), rows A29-A66 in `notes/09_discrepancies.md`,
  `yaml/l2_products.yaml` rewritten to the real files.

### Changed
- Reference notes: L2 SSM 3.7 starts on 2026-09-12 (HydroGNSS-1) and 2026-09-26 (HydroGNSS-2), not in October
  (notes 10, `yaml/l2_products.yaml`, A66); an L3 SSM file is not one UTC day (A65).
- README, `docs/architecture.md`, `docs/hydrognss.md`, `docs/development.md` describe the current access modes
  and readers. Roadmap: M3 status, case-study decision (D3), M3 completion criterion.

## [0.2.0] - 2026-11-29 (internal release, private repository)

### Added
- Per-granule track index (`pysgras.access.trackindex`): latitude, longitude (circular interval)
  and time ranges plus transmitter ids per track, stored as Parquet under `data/index`. Filled as a
  by-product of remote reads and used to skip tracks outside the AOI; `pysgras index` builds complete
  indexes for a period; `pysgras passes` lists tracks crossing an AOI from the index only.
  `--no-index` for `extract` and `read`.
- Track index format 2: decimated track path (every 10 s) with its largest steps, so a track is
  skipped unless a path segment meets the AOI (segment-box test, 0.1 deg margin); integer ids stored
  as integers. On 300 random boxes: no missed track, 65 false candidates (ranges only: 1049).
- `pysgras index --update` (per satellite, from 7 days before the newest indexed granule to today)
  and `pysgras index --status`; Windows scheduled task scripts in `tools/windows/`; docs page
  `track-index.md` with the cron equivalent.
- Varmap registry (`varmaps/registry.yaml`): the reader picks the varmap from `L1Merge_ProcessorVersion`
  (1.4.3.x and 1.4.4.x use v1; unknown versions warn); `optional` varmap entries; `varmap_missing` and
  `pysgras_varmap` in the read statistics. Real-data tests run on every local granule (both versions).
- `pysgras benchmark` (`pysgras.benchmark`): times the local read, index build, index query,
  in-place remote read (with and without the index), full download and remote DDM read for square
  AOIs of several sizes; CSV rows plus an environment JSON (versions, CPU, block size, round-trip
  time). Docs page `benchmarks.md`.
- Coherent-channel reader (`pysgras.missions.hydrognss.coherent.read_coherent`, `pysgras read
  --coherent`, `read_remote_coherent`): 25 Hz L1B-CC samples per channel (coherence coefficient,
  flag, normalized amplitude, high sampling rate reflectivity, positions); the 1.4.4.1 extras are
  optional columns. Track screening by the 1 Hz path and index only for L1B-CC versions whose
  samples stay within the DDM seconds (2.1.8.x); 2.1.7.2 is screened sample by sample.
  New 1 Hz column `coherent_fraction` (`PercentageCoherenceCoefficient`).
- `read_remote_ddms(max_n=)`.
- L1a calibration readers (`pysgras.missions.hydrognss.calibration`, varmap `l1a_aux_v1.yaml`,
  `pysgras calib`): direct-signal power files (system gain, antenna and receiver temperature, CM1
  and CM3 EIRP) and blackbody files (one row per DDM, burst numbers, DDMs in power counts).
  `pysgras get --kind bb_nadir_l1_lhcp ... bb_zenith_l5` selects one blackbody file.
- Local mirror (`pysgras.access.mirror`, `pysgras mirror [--kinds l1 calibration ...] [--status]`,
  setting `mirror_dir`, default `data/raw`): `extract` and `read --date` read mirrored files locally;
  `extract --mode local` reads only the mirror and never connects. `--no-mirror` to ignore it.
- `extract --table coherent [--channels]`: 25 Hz coherent-channel tables per granule
  (`write_points(canonical=False)`).

### Fixed
- `pysgras inspect` on files without groups (calibration files).

## [0.1.0] - 2026-11-27 (internal release, private repository)

### Added
- Project skeleton (src layout, hatchling, MIT license, conda environment, CI).
- Canonical specular-point schema and Parquet storage (hive partitions).
- Settings loader (TOML + environment variables).
- SFTP client with retries, HydroGNSS directory layout, granule catalog, SQLite manifest.
- HydroGNSS L1 metadata reader driven by a version varmap (draft varmap, names pending).
- NetCDF structure inspector (`pysgras inspect`).
- AOI handling (presets, bbox, GeoJSON polygon) and quality screening with reports.
- EASE-Grid 2.0 grids and per-cell aggregation.
- Coverage (density, cumulative coverage), revisit and grouped statistics.
- Raster sampling for land cover and terrain.
- Map and distribution plots.
- CLI: config, ls, probe, inventory, get, inspect (local or remote), read, extract.
- Resumable chunked SFTP download with progress; absolute-path resolution for the HydroGNSS server.
- Remote HDF5 inspection over SFTP (h5py) with read counters.
- Real HydroGNSS L1 merged varmap (v1), h5py reader with root prefilter and datenum time.
- BlockCacheFile: block-cached, pipelined remote reads; `extract --mode remote|download`.
- Quality flags mapped to L1b, NOC PX and IEEC CX flags; presets `default` and `px`.
- CLI `read` (local/remote with stats) and `timecheck`.
- ESA CCI Land Cover labels and groups for the native `land_type`.
- Example notebooks 01-05 (access, one granule, period extraction, coverage/revisit, reflectivity/land cover).
- Defaults tuned: 128 KiB remote blocks, 64 KiB SFTP requests; connect retry with backoff.
- Varmap: noise and power terms (reflected power, MeanNoise, DDMPixelValueNoise, NoiseKurtosis,
  AntennaTemperatureNadir).
- Parquet writes use a hidden temp name (safe concurrent reads).
- Root ActiveTracks prefilter disabled after validation (ids do not match track groups);
  reader probes tracks latitude-first instead.
- HydroGNSS reference notes (`docs/reference/hydrognss/`): archive layout, L1 structure, DDM,
  SNR and calibration, quality flags, codes, L2/L3 products, antenna patterns, and the known
  conflicts between documents, files and code, with machine-readable YAML tables.
- Flag bit 12 `gain_estimate` (L1b SystemGainSourceFlagNadir).
- Column `psr_peak_offset` (IEEC DDMPeakOffsetDistance); quality preset `coherence` and
  `QualityCriteria.max_values`.
- Granule root attributes (processor versions, L1b flag thresholds) stored as Parquet metadata;
  `io.read_granule_attrs`.
- DDM reader: optional scaling to power counts with DDMOutputNumericalScaling from the metadata
  file, tracking-point row, delay and Doppler axes, noise rows derived from the tracking point;
  `read_remote_ddms` reads the metadata terms by default.
- `add_snow_ice_labels` for SnowIceCover codes.

### Changed
- Signal labels matched case-insensitively.
- Varmap and docs give the documented units: EIRP dBW, AntennaTemperatureNadir K, Sigma0 dB.
- `DDMSet.normalized()` default noise rows: top rows down to 5 rows above the tracking point
  (was 10 rows); falls back to 10 rows when the tracking point is unknown.

