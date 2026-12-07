# Development

## Set up

```bash
git clone https://github.com/cemalialtuntas/pysgras.git
cd pysgras
pip install -e ".[all,dev,docs]"
```

Python 3.10 or later; `environment.yml` creates the same environment with conda.

## Tests and style

```bash
pytest                       # all tests, with the coverage of src (at least 80 % is required)
ruff check src tests tools   # style and common errors
```

The tests need no HydroGNSS data and no server. They write small product files with the generators of
`pysgras.testing` (Level 1 metadata, delay-Doppler maps, coherent channel, Level 2 and Level 3 files,
calibration files) and run the readers, the pipeline and the commands on them. Server access is tested against a
fake SFTP server on a local folder. A few tests use real files when they are present on the computer and are
skipped otherwise.

## Synthetic sample data

`tools/make_synthetic_sample.py` builds the synthetic sample archive: it simulates Level 1 and Level 2 product
files with `pysgras.testing`, extracts them with the same pipeline as real products and packs the folder with
`pysgras.sample.pack`. The build is deterministic (fixed seed), so the same archive comes out on every computer.
`tools/make_sample.py`, `tools/make_sample_raw.py` and `tools/make_sample_zip.py` build the archive with
HydroGNSS extracts for account holders.

## Documentation

The pages of this manual are in `docs/` and the order is the `nav` of `mkdocs.yml`.

```bash
python tools/cli_reference.py          # writes docs/cli.md from the --help text of every command
mkdocs serve                           # the web manual at http://127.0.0.1:8000, updated on every save
mkdocs build --strict                  # the web manual into site/, stops on broken links
python tools/build_manual.py --tex     # the PDF manual into site/pdf/, with its LaTeX source
```

The API pages are generated from the docstrings, so a change of a docstring changes the manual.
`tools/cli_reference.py --check` reports when the command page no longer matches the program. The PDF manual
needs Pandoc and a TeX distribution with XeLaTeX (MiKTeX on Windows, TeX Live on Linux and macOS).

## Conventions

- Commit messages are plain and imperative and carry no tool attribution lines.
- Versions follow semantic versioning: a bug fix raises the last number, a new feature that keeps the existing
  use raises the middle number, a change that breaks existing scripts raises the first number. v0.1.0 to v0.4.0
  were internal releases; v1.0.0 is the first public release.
- Releases: the version in `src/pysgras/__init__.py` and a heading in `CHANGELOG.md` are updated, and a tag
  `vX.Y.Z` is pushed. The release workflow of the repository then runs the tests, builds the package, publishes it
  on PyPI and opens the GitHub release with the PDF manual. The sample data sets are archived on Zenodo
  separately; a new version of them gets a new record and its address and checksum go into
  `src/pysgras/sample.py`.
- A new product version gets a new variable map under `src/pysgras/missions/hydrognss/varmaps/`, selected
  by the processor version in the file, and a test with a generated file of that version.
- Every table written by the package carries the version of the table format (`pysgras.SCHEMA_VERSION`).
  A removed column or a changed type, unit or meaning raises the major number; new columns or flag bits raise
  the minor number.
- Logo and banner: `docs/assets/` (SVG). The lettering is the Poppins typeface (SIL Open Font License)
  converted to outlines, so no font is needed to show it. The mark is the horseshoe of a delay-Doppler map
  over a rough surface.
