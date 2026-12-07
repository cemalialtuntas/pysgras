"""Reference data modules (SMAP L3, USCRN, ERA5-Land): synthetic files, no network."""

import shutil

import h5py
import numpy as np
import pandas as pd
import pytest
import xarray as xr

from pysgras.cli import build_parser
from pysgras.config import load_settings
from pysgras.grid.ease2 import get_grid
from pysgras.reference import era5land, get_source, smap, uscrn

BOX = (-103.0, 33.5, -94.5, 40.0)


# ------------------------------------------------------------------ SMAP --
def _smap_file(path, day="20260801", grid="ease2-36km"):
    """SMAP L3 look-alike: soil moisture only inside the window of BOX, one cell not recommended."""
    g = get_grid(grid)
    r0, r1, c0, c1 = g.window(BOX)
    with h5py.File(path, "w") as f:
        for group, sfx, base in (("Soil_Moisture_Retrieval_Data_AM", "", 0.10),
                                 ("Soil_Moisture_Retrieval_Data_PM", "_pm", 0.30)):
            sm = np.full((g.nrows, g.ncols), -9999.0, dtype="float32")
            sm[r0:r1 + 1, c0:c1 + 1] = base
            sm[r0, c0] = -9999.0                       # one cell without retrieval
            sm[0, 0] = 0.5                             # far outside the box
            flag = np.zeros((g.nrows, g.ncols), dtype="uint16")
            flag[r0 + 1, c0 + 1] = 5                   # bit 0 set: not recommended
            sec = np.full((g.nrows, g.ncols), -9999.0)
            sec[r0:r1 + 1, c0:c1 + 1] = 838987200.0    # seconds after the J2000 epoch
            grp = f.create_group(group)
            d = grp.create_dataset(f"soil_moisture{sfx}", data=sm)
            d.attrs["_FillValue"] = np.float32(-9999.0)
            grp.create_dataset(f"retrieval_qual_flag{sfx}", data=flag)
            grp.create_dataset(f"tb_time_seconds{sfx}", data=sec)
    return (r1 - r0 + 1) * (c1 - c0 + 1)


def test_smap_read_file(tmp_path):
    p = tmp_path / "SMAP_L3_SM_P_20260801_R19240_001.h5"
    n = _smap_file(p)
    df = smap.read_file(p, bbox=BOX)
    assert len(df) == n - 1 and set(df["overpass"]) == {"AM"}
    assert (df["product"] == "SPL3SMP").all() and (df["crid"] == "R19240").all()
    assert df["date"].iloc[0] == pd.Timestamp("2026-08-01")
    assert np.allclose(df["sm"], 0.10) and (~df["recommended"]).sum() == 1
    assert df["lat"].between(33.0, 40.5).all() and df["lon"].between(-103.5, -94.0).all()
    expected = smap.J2000_UTC + pd.Timedelta(seconds=838987200.0)
    assert abs(df["time"].iloc[0] - expected) < pd.Timedelta(seconds=1)
    both = smap.read_file(p, bbox=BOX, passes=("AM", "PM"))
    assert len(both) == 2 * (n - 1) and np.allclose(both[both.overpass == "PM"]["sm"], 0.30)
    assert len(smap.read_file(p)) == n                 # whole grid: plus the cell at (0, 0)
    assert smap.parse_name("SMAP_L3_SM_P_E_20261031_R19240_002.h5")["product"] == "SPL3SMP_E"


def test_smap_fetch_resume_and_limit(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    items = []
    for day in ("20260801", "20260802"):
        name = f"SMAP_L3_SM_P_{day}_R19240_001.h5"
        _smap_file(src / name, day)
        items.append({"date": pd.Timestamp(day), "name": name, "size_mb": 600.0, "granule": name})
    calls = {"download": 0}

    def fake_download(batch, raw_dir, threads=4):
        calls["download"] += len(batch)
        raw_dir.mkdir(parents=True, exist_ok=True)
        return [shutil.copy(src / i["name"], raw_dir / i["name"]) for i in batch]

    monkeypatch.setattr(smap, "search", lambda *a, **k: list(items))
    monkeypatch.setattr(smap, "download", fake_download)
    out = tmp_path / "ref"
    kw = dict(product="SPL3SMP")
    with pytest.raises(smap.TooLarge) as e:
        smap.fetch(BOX, "2026-08-01", "2026-08-03", out, max_gb=1.0, **kw)
    assert e.value.n_files == 2 and calls["download"] == 0
    c = smap.fetch(BOX, "2026-08-01", "2026-08-03", out, size_only=True, **kw)
    assert c["to_download_gb"] == pytest.approx(1.17, abs=0.01) and calls["download"] == 0
    c = smap.fetch(BOX, "2026-08-01", "2026-08-03", out, max_gb=5.0, **kw)
    assert c["done"] == 2 and c["missing"] == 1 and c["failed"] == 0
    assert not (out / "smap" / "raw").exists()         # global files deleted after the cut
    c2 = smap.fetch(BOX, "2026-08-01", "2026-08-02", out, **kw)
    assert c2["skipped"] == 2 and c2["done"] == 0 and calls["download"] == 2
    assert (out / "smap" / "smap_SPL3SMP_20260803.missing").is_file()

    def no_search(*a, **k):
        raise AssertionError("no search when every day is done or known to be missing")

    monkeypatch.setattr(smap, "search", no_search)
    c3 = smap.fetch(BOX, "2026-08-01", "2026-08-03", out, **kw)
    assert c3["skipped"] == 2 and c3["missing"] == 1 and c3["done"] == 0
    df = smap.read(out)
    assert df["date"].nunique() == 2 and len(df) == c["rows"]
    with pytest.raises(FileNotFoundError):
        smap.read(out, product="SPL3SMP_E")            # the 36 km files do not match the 9 km pattern
    assert len(smap.read(out, product="SPL3SMP", start="2026-08-02")) == len(df) // 2
    assert len(smap.read(out, recommended=True)) == len(df) - 2


# ----------------------------------------------------------------- USCRN --
def _uscrn_text(wban, lon, lat, sm5):
    rows = []
    for k, day in enumerate(("20260731", "20260801", "20260802")):
        v = [wban, day, "2.622", f"{lon:.2f}", f"{lat:.2f}", "35.0", "20.0", "27.5", "27.4", f"{k * 1.5:.1f}",
             "25.0", "C", "50.0", "18.0", "30.0", "80.0", "20.0", "45.0", sm5[k], "0.150", "0.200",
             "-99.000", "-99.000", "28.0", "27.0", "26.0", "-9999.0", "-9999.0"]
        rows.append(" ".join(v))
    return "\n".join(rows) + "\n"


def test_uscrn_fetch(tmp_path, monkeypatch):
    names = ["CRND0103-2026-OK_Stillwater_2_W.txt", "CRND0103-2026-KS_Oakley_19_SSW.txt",
             "CRND0103-2026-AZ_Tucson_11_W.txt", "readme.txt"]
    pages = {
        "2026/": " ".join(f'<a href="{n}">{n}</a>' for n in names),
        names[0]: _uscrn_text("53926", -97.09, 36.12, ["0.210", "-99.000", "0.190"]),
        names[1]: _uscrn_text("93997", -100.96, 38.87, ["0.100", "0.110", "0.120"]),
        names[2]: _uscrn_text("53131", -111.17, 32.24, ["0.050", "0.050", "0.050"]),
    }
    seen = []

    def fake_get(url):
        seen.append(url)
        return pages[next(k for k in pages if url.endswith(k))]

    monkeypatch.setattr(uscrn, "_get", fake_get)
    assert len(uscrn.list_files(2026)) == 3 and uscrn.list_files(2026, states=["ok"]) == [
        "CRND0103-2026-OK_Stillwater_2_W.txt"]
    c = uscrn.fetch(BOX, "2026-08-01", "2026-08-02", tmp_path)
    assert c == {"files": 3, "failed": 0, "stations": 2, "rows": 4, "sm_5cm_days": 3}
    df = uscrn.read(tmp_path)
    assert set(df["station"]) == {"Stillwater 2 W", "Oakley 19 SSW"} and set(df["state"]) == {"OK", "KS"}
    ok = df[df.station == "Stillwater 2 W"].sort_values("date")
    assert np.isnan(ok["sm_5cm"].iloc[0]) and ok["sm_5cm"].iloc[1] == pytest.approx(0.19)
    assert ok["rain_mm"].tolist() == [1.5, 3.0] and df["sm_50cm"].isna().all()
    st = uscrn.stations(df)
    assert len(st) == 2 and st.set_index("station").loc["Stillwater 2 W", "sm_5cm_pct"] == 50.0
    seen.clear()
    uscrn.fetch(BOX, "2026-08-01", "2026-08-02", tmp_path, states=["KS"])
    assert sum(u.endswith(".txt") for u in seen) == 1


# -------------------------------------------------------------- ERA5-Land --
def _era5_file(path, request):
    times = pd.to_datetime([f"{request['year']}-{request['month']}-{d} 00:00" for d in request["day"]])
    n, w, s, e = request["area"]
    lat, lon = np.arange(n, s - 0.01, -0.5), np.arange(w, e + 0.01, 0.5)
    tp = np.full((len(times), len(lat), len(lon)), 0.002)          # 2 mm
    tp[0] = -1e-9                                                   # packing noise below zero
    ds = xr.Dataset({"tp": (("valid_time", "latitude", "longitude"), tp)},
                    coords={"valid_time": times, "latitude": lat, "longitude": lon})
    ds.to_netcdf(path)


def test_era5land_requests_and_fetch(tmp_path, monkeypatch):
    reqs = era5land.requests_for(BOX, "2026-08-30", "2026-09-02")
    assert [k for k, _ in reqs] == ["202608", "202609"]
    assert reqs[0][1]["day"] == ["31"] and reqs[1][1]["day"] == ["01", "02", "03"]
    assert reqs[0][1]["area"] == [40.0, -103.0, 33.5, -94.5] and reqs[0][1]["time"] == ["00:00"]

    class FakeClient:
        calls = 0

        def retrieve(self, dataset, request, target):
            assert dataset == "reanalysis-era5-land"
            FakeClient.calls += 1
            _era5_file(target, request)

    monkeypatch.setattr(era5land, "_client", lambda settings=None: FakeClient())
    c = era5land.fetch(BOX, "2026-08-30", "2026-09-02", tmp_path)
    assert c["requests"] == 2 and c["days"] == 4 and FakeClient.calls == 2
    df = era5land.read(tmp_path)
    assert sorted(df["date"].unique()) == list(pd.date_range("2026-08-30", "2026-09-02"))
    first = df[df.date == "2026-08-30"]["rain_mm"]
    assert (first == 0.0).all() and np.allclose(df[df.date == "2026-09-01"]["rain_mm"], 2.0)
    assert df["lon"].between(-103, -94.5).all() and df["lat"].between(33.5, 40).all()
    mean = era5land.daily_mean(df)
    assert len(mean) == 4 and mean["rain_mm"].iloc[-1] == pytest.approx(2.0)
    c2 = era5land.fetch(BOX, "2026-08-30", "2026-09-02", tmp_path)
    assert c2["reused"] == 2 and FakeClient.calls == 2             # monthly files reused
    c3 = era5land.fetch(BOX, "2026-08-30", "2026-09-05", tmp_path)
    assert c3["requests"] == 1 and c3["reused"] == 1 and c3["days"] == 7


# ------------------------------------------------------- config and CLI --
def test_reference_settings_and_cli(tmp_path, monkeypatch):
    cfg = tmp_path / "pysgras.toml"
    cfg.write_text('[earthdata]\nuser = "u"\npassword = "p"\n[cds]\nkey = "abc"\n', encoding="utf-8")
    for var in ("PYSGRAS_EARTHDATA_USER", "PYSGRAS_EARTHDATA_PASSWORD", "PYSGRAS_CDS_KEY", "PYSGRAS_CDS_URL"):
        monkeypatch.delenv(var, raising=False)
    s = load_settings(cfg)
    assert (s.earthdata_user, s.earthdata_password, s.cds_key) == ("u", "p", "abc")
    assert s.cds_url.startswith("https://cds.climate.copernicus.eu")
    m = s.masked()
    assert m["earthdata_password"] == "***" and m["cds_key"] == "***" and "abc" not in repr(s)
    a = build_parser().parse_args(["ref", "smap", "--aoi=-103,33.5,-94.5,40", "--start", "2026-08-01",
                                   "--end", "2026-10-31", "--max-gb", "10", "--smap-product", "SPL3SMP"])
    assert a.source == "smap" and a.max_gb == 10.0 and a.passes == ["AM"]
    assert get_source("ERA5-Land") is era5land
    with pytest.raises(ValueError):
        get_source("imerg")
