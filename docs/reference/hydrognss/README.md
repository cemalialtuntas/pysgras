# HydroGNSS reference notes

Short, code-oriented notes extracted from the official HydroGNSS documents
(https://www.hydrognss.org/resources/documentation/). They map the documented variables, flags and
codes to the PySGRAS code.

Scope: spaceborne GNSS-R (HydroGNSS). Not related to ground-based GNSS-IR.

## Layout

| Path | Content |
|---|---|
| `sources.yaml` | Document ids, titles, versions, dates, local file names and md5 |
| `notes/01_archive_layout.md` | User FTP layout, granules, file names, time reference |
| `notes/02_l1_structure.md` | L1a, L1b, L1b_ext and merged metadata structure |
| `notes/03_ddm.md` | DDM definition, axes, tracking point, noise window, bounding box, scaling |
| `notes/04_snr_calibration.md` | SNR, received power, antenna temperature, reflectivity, sigma0, CM1/CM2/CM3 |
| `notes/05_quality_flags.md` | L1b, NOC PX, IEEC CX/CC flags and thresholds |
| `notes/06_codes.md` | LandType, SnowIceCover, CoastProximity and enum codes |
| `notes/07_level2_level3.md` | L2 and L3 product structure |
| `notes/08_antenna_patterns.md` | Receiver antenna pattern workbooks |
| `notes/09_discrepancies.md` | Documents vs real files vs PySGRAS code |
| `notes/10_l2_inventory.md` | L2/L3 products on the server: layout, coverage, sizes, versions |
| `notes/11_l1_l2_consistency.md` | L1 vs L2 on two granules: rows, positions, flags, SSM cell reflectivity |
| `yaml/l1_merged_variables.yaml` | Variables (group, units, dtype, source processor, doc ref) |
| `yaml/flags.yaml` | Flag variables, polarity, thresholds, composition |
| `yaml/codes.yaml` | Code tables (LandType, SnowIceCover, enums) |
| `yaml/ddm_config.yaml` | Nominal ZTC and L1b processing configuration |
| `yaml/l2_products.yaml` | L2/L3 file names, folders, main variables |

## Conventions

- References use document ids from `sources.yaml`, e.g. `PM5 A.4.3.3.3.1 p.85`.
- `FILE` means a value observed in a real product (HG1 2026-08-01 H06,
  L1Merge 1.4.4.1, L1b 1.4.4.0, L1B-PX OP Beta R9 v0.39, L1B-CX 2.1.5.4).
  `DATA` means a statistic from extracted points (Iberia, 2026-08-01..03, 9926 rows).
- Where a document and the files disagree, the YAML gives both and `use:` tells
  which one the code follows.
- Notes are paraphrased summaries with section references. The original documents are
  copyrighted (SSTL, NOC, IEEC, CRAS, FMI, IFAC) and are kept only locally in
  `reference/raw/hydrognss/` (git-ignored). Do not copy text or figures from them into the repo.
