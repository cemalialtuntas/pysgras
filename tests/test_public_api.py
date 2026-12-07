"""Public names: __all__ of every module, short import paths, keyword-only arguments."""

import importlib
import inspect
import pkgutil
import subprocess
import sys

import pandas as pd
import pytest

import pysgras

MODULES = sorted(m.name for m in pkgutil.walk_packages(pysgras.__path__, "pysgras.")
                 if not m.name.endswith(("__main__", ".cli")) and ".varmaps" not in m.name)


@pytest.mark.parametrize("name", ["pysgras", *MODULES])
def test_all_names_exist(name):
    module = importlib.import_module(name)
    assert hasattr(module, "__all__"), f"{name} has no __all__"
    missing = [n for n in module.__all__ if not hasattr(module, n)]
    assert not missing, f"{name}: {missing}"
    assert len(set(module.__all__)) == len(module.__all__)


@pytest.mark.parametrize("name", MODULES)
def test_public_names_have_docstrings(name):
    module = importlib.import_module(name)
    if module.__name__ != name or name.endswith("._common"):
        return
    missing = []
    for n in module.__all__:
        obj = getattr(module, n)
        if not (inspect.isfunction(obj) or inspect.isclass(obj)) or obj.__module__ != name:
            continue
        if not inspect.getdoc(obj):
            missing.append(n)
        if inspect.isclass(obj):
            for m, member in vars(obj).items():
                target = member.fget if isinstance(member, property) else member
                if not m.startswith("_") and callable(target) and not (target.__doc__ or "").strip():
                    missing.append(f"{n}.{m}")
    assert not missing, f"{name}: no docstring for {missing}"


def test_short_import_paths():
    from pysgras.access import BlockCacheFile, Granule, SFTPClient, find_file, mirror, trackindex  # noqa: F401
    from pysgras.analysis import join_l2, l1_cells, match_grid, region_series, with_cells  # noqa: F401
    from pysgras.filters import AOI, apply_l2, as_bbox, clip, quality, ssm_cells  # noqa: F401
    from pysgras.grid import EASE2Grid, aggregate, fill_gaps, get_grid, to_array  # noqa: F401
    from pysgras.grid.aggregate import aggregate as deep
    from pysgras.missions.hydrognss import (  # noqa: F401
        DDMSet,
        describe_h5,
        flags,
        read_coherent,
        read_ddms,
        read_l1,
        read_l2,
        read_l3,
    )
    from pysgras.missions.hydrognss.l1 import read_l1_metadata
    from pysgras.pipeline import run_extract, run_index, run_product_extract  # noqa: F401
    from pysgras.plot import ddm_map, grid_map, map_panels, shared_colorbar, tracks  # noqa: F401

    assert aggregate is deep                      # the long paths stay valid
    assert read_l1_metadata is read_l1            # earlier name of read_l1


def test_optional_arguments_are_keyword_only(tmp_path):
    from pysgras.missions.hydrognss import read_ddms, read_l1, read_l2, read_l3
    from pysgras.plot import ddm_map, grid_map, tracks

    with pytest.raises(TypeError):
        pysgras.read_points(tmp_path, "2026-10-01")
    with pytest.raises(TypeError):
        pysgras.write_points(pd.DataFrame(), tmp_path, "g", "HydroGNSS", "HG1", 2026, 10, "zstd")
    with pytest.raises(TypeError):
        read_l1("file.nc", None)
    with pytest.raises(TypeError):
        read_l2("file.nc", "SSM", None)
    with pytest.raises(TypeError):
        read_l3("file.nc", "L3-SSM", None)
    with pytest.raises(TypeError):
        read_ddms("file.nc", 1, 0, None, 0.6)
    with pytest.raises(TypeError):
        grid_map(pd.DataFrame(), "v", (0, 0, 1, 1), "ease2-25km")
    with pytest.raises(TypeError):
        tracks(pd.DataFrame(), (0, 0, 1, 1), "sat_id")
    with pytest.raises(TypeError):
        ddm_map(None, None, None, None)


def test_light_imports():
    """The core, the grid and the readers load without the SFTP library and without matplotlib."""
    code = ("import sys, pysgras, pysgras.grid, pysgras.filters, pysgras.analysis, pysgras.plot, "
            "pysgras.missions.hydrognss, pysgras.access; "
            "print(int('paramiko' in sys.modules), int('matplotlib' in sys.modules))")
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    out = run.stdout.split()
    assert out[-2:] == ["0", "0"]
