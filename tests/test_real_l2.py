"""Real-data checks of the L2 readers on local sample files (skipped when absent).

Samples: ``data/samples/l2/<product>/<granule>/<file>.nc`` (one file per product and processor version,
fetched by the M3 structure check), or ``PYSGRAS_L2_FILES`` (paths separated by the path separator).

- reader: table values equal values read directly with h5py (independent code path, guided only by
  the variable names in the varmap);
- product: observed product behaviour (version -> varmap, time span, flag relations). A failure there
  means the product changed; update docs/reference/hydrognss and the varmaps.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

h5py = pytest.importorskip("h5py")

from pysgras.missions.hydrognss.l1 import load_varmap  # noqa: E402
from pysgras.missions.hydrognss.l2 import products, read_l2, tables  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[1] / "data/samples/l2"
if os.environ.get("PYSGRAS_L2_FILES"):
    FILES = [Path(p) for p in os.environ["PYSGRAS_L2_FILES"].split(os.pathsep) if p]
else:
    FILES = sorted(p for code in products() for p in SAMPLES.glob(f"{code}/*/*.nc"))
CASES = [(p, t) for p in FILES for t in (tables(p.parent.parent.name) or [None])]

pytestmark = [
    pytest.mark.realdata,
    pytest.mark.skipif(not FILES, reason=f"no local L2 sample in {SAMPLES}"),
]
TRACK = re.compile(r"^\d{6}$")
EXPECTED_VARMAP = {
    "SSM": lambda v: "l2_ssm_v2.yaml" if v.startswith("3.7") else "l2_ssm_v1.yaml",
    "FT": lambda v: "l2_ft_v1.yaml",
    "SI": lambda v: "v2.yaml" if v.startswith("4.") else "v1.yaml",
    "FB": lambda v: "l2_fb_v2.yaml" if "2." in v else "l2_fb_v1.yaml",
    "SWS": lambda v: "l2_sws_v1.yaml",
}


def _id(case) -> str:
    p, t = case
    return f"{p.parent.parent.name}{'-' + t if t else ''}-{p.parent.name}"


def _raw(path: Path, vm: dict, var: str) -> np.ndarray:
    """``var`` for every track row that the reader keeps (valid positions), concatenated in track order."""
    grp_path = (vm.get("group") or "").strip("/")
    out = []
    with h5py.File(path, "r") as f:
        for t in sorted(k for k in f if TRACK.match(k)):
            g = f[t][grp_path] if grp_path else f[t]
            if vm["lat"] not in g or g[vm["lat"]].ndim == 0 or g[vm["lat"]].shape[0] == 0:
                continue
            lat = np.asarray(g[vm["lat"]][()], dtype="float64")
            lon = np.asarray(g[vm["lon"]][()], dtype="float64")
            for ds, a in ((g[vm["lat"]], lat), (g[vm["lon"]], lon)):
                fv = ds.attrs.get("_FillValue")
                if fv is not None:
                    a[a == np.asarray(fv).reshape(-1)[0]] = np.nan
            keep = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) <= 90) & (np.abs(lon) <= 360)
            n = lat.size
            if var in g and g[var].ndim == 1 and g[var].shape[0] == n:
                a = np.asarray(g[var][()], dtype="float64")
            else:
                a = np.full(n, np.nan)
            out.append(a[keep])
    return np.concatenate(out) if out else np.array([])


def _num(s: pd.Series) -> np.ndarray:
    return pd.to_numeric(s.astype("object"), errors="coerce").to_numpy(dtype="float64")


@pytest.fixture(scope="module", params=CASES, ids=_id)
def sample(request):
    path, table = request.param
    st: dict = {}
    df = read_l2(path, table=table, stats=st)
    return path, df, st, load_varmap(st["varmap"])


def test_version_and_varmap(sample):
    path, df, st, vm = sample
    assert st["product"] == path.parent.parent.name
    assert st["varmap_missing"] == []
    assert not st.get("length_mismatch"), st.get("length_mismatch")
    assert st["varmap"].endswith(EXPECTED_VARMAP[st["product"]](str(st["product_version"])))
    sat, rest = path.parent.name.split("_", 1)
    assert df["granule_id"].iloc[0] == f"{sat}_L2-{st['product']}_{rest}"


def test_rows_and_positions_equal_h5py(sample):
    path, df, st, vm = sample
    lat = _raw(path, vm, vm["lat"])
    assert len(df) == lat.size
    np.testing.assert_allclose(df["sp_lat"].to_numpy(), lat, rtol=0, atol=1e-9)
    if st["product"] == "SI" and str(st["product_version"]).startswith("4."):
        assert st["bad_position"] == 0  # 3.1.x has invalid coherent positions, 4.0 not


def test_values_equal_h5py(sample):
    path, df, st, vm = sample
    for col, spec in vm["vars"].items():
        raw = _raw(path, vm, spec["var"])
        for fv in spec.get("missing") or []:
            raw = np.where(raw == fv, np.nan, raw)
        if spec.get("codes"):
            codes = {int(k): v for k, v in spec["codes"].items()}
            for code, label in codes.items():
                assert int((df[col] == label).sum()) == int((raw == code).sum()), (col, label)
            continue
        dt = spec.get("dtype", "float32")
        got = _num(df[col])
        if dt == "boolean":
            want = np.where(np.isnan(raw), np.nan, (raw != 0).astype(float))
            np.testing.assert_array_equal(got, want, err_msg=col)
        elif dt[0].isupper():
            np.testing.assert_array_equal(got, raw, err_msg=col)
        else:
            want = raw * float(spec.get("scale", 1.0))
            np.testing.assert_allclose(got, want, rtol=1e-6, atol=1e-6, equal_nan=True, err_msg=col)


def test_product_relations(sample):
    path, df, st, vm = sample
    v = str(st["product_version"])
    if st["product"] == "SSM":
        w = df["ssm_quality"].dropna().to_numpy(dtype="uint64")
        if v.startswith("3.7"):
            assert int(df["q_any"].sum()) == 0                       # 3.7 does not set bit 1
        else:
            assert (((w & np.uint64(1)) != 0) == ((w & ~np.uint64(1)) != 0)).all()
    if st["product"] == "FB":
        assert int(df["agb_valid"].sum()) == int(df["agb"].notna().sum())  # AGB only where the flag is good
    if st["product"] == "SWS":
        assert not (df["u10"].notna() & ~df["qc_pass"].fillna(False).astype(bool)).any()
    if st["product"] == "SI" and v.startswith("3.1") and st["table"] == "l2_si_low":
        assert not (df["si_bad"] == False).any()  # noqa: E712  3.1.x: no row flagged good


def test_times_within_granule(sample):
    path, df, st, vm = sample
    t = df["time"].dropna()
    hh = int(path.parent.name[-2:])
    day = pd.Timestamp(path.parent.name.split("_")[1], tz="UTC")
    margin = pd.Timedelta(seconds=2)  # SI 25 Hz samples also stay inside (checked on all samples)
    assert t.min() >= day + pd.Timedelta(hours=hh - 3) - margin
    assert t.max() <= day + pd.Timedelta(hours=hh + 3) + margin


def test_sws_channels():
    files = [p for p in FILES if p.parent.parent.name == "SWS"]
    if not files:
        pytest.skip("no SWS sample")
    st: dict = {}
    df = read_l2(files[0], channels=True, stats=st)
    assert st["varmap_missing"] == [] and set(df["channel"].unique()) <= {0, 1, 2, 3}
    track = read_l2(files[0])
    c0 = df[df["channel"] == 0].set_index(["track_id", "time"])["u10"]
    t0 = track.set_index(["track_id", "time"])["u10"].reindex(c0.index)
    np.testing.assert_allclose(c0.to_numpy(dtype=float), t0.to_numpy(dtype=float), equal_nan=True)
