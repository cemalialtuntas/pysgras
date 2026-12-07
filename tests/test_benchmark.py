"""Benchmark harness on the synthetic L1 file (local and query cases only, no network)."""

import csv
import json

import pandas as pd
import pytest

from pysgras import benchmark as bm
from pysgras.access import trackindex as ti
from pysgras.missions.hydrognss.l1 import build_track_index
from tests.test_l1_reader import _make


def test_granule_id_and_boxes():
    g = bm.granule_from_id("HG2_L1_20260801_H18")
    assert (g.sat, g.hour, g.day.isoformat(), g.id) == (2, 18, "2026-08-01", "HG2_L1_20260801_H18")
    with pytest.raises(ValueError):
        bm.granule_from_id("HG1_L2_20260801_H18")
    boxes = bm.aoi_boxes((32.0, 39.0), (2, 10))
    assert [b[0] for b in boxes] == ["box2", "box10", "global"]
    assert boxes[0][2] == (31.0, 38.0, 33.0, 40.0)
    with pytest.raises(ValueError):
        bm.aoi_boxes((179.0, 0.0), (4,))


def test_local_and_query_cases(tmp_path):
    raw = tmp_path / "raw" / "HG1_L1_20260801_H00"
    raw.mkdir(parents=True)
    f = raw / "metadata_L1_merged.nc"
    _make(f)
    entries, meta = build_track_index(f)
    g = bm.granule_from_id("HG1_L1_20260801_H00")
    ti.save(ti.index_path(tmp_path / "idx", g), entries, {**meta, "granule_id": g.id, "file_size": 1})
    out = bm.run(tmp_path / "res" / "b.csv", local=[f], index_dir=tmp_path / "idx", center=(32.0, 39.0),
                 sizes=(4.0,), repeat=2, cases=("local", "query"))
    with open(out, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert {r["status"] for r in rows} == {"done"}
    df = pd.DataFrame(rows)
    assert (df["case"] == "local_index").sum() == 2
    rd = df[df["case"] == "local_read"]
    assert len(rd) == 2 * 2 * 2                                # 2 AOIs x 2 repeats x 2 modes
    box = rd[rd["aoi"] == "box4"]
    assert set(box["n_points"]) == {"20"}                      # same points with and without index
    assert set(box[box["mode"] == "index"]["tracks_skipped_index"]) == {"1"}
    q = df[df["case"] == "query"]
    assert set(q[q["aoi"] == "box4"]["n_items"]) == {"2"} and set(q[q["aoi"] == "global"]["n_items"]) == {"3"}
    env = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert env["pysgras"] and "sftp_host" not in env and env["sizes"] == [4.0]
    s = bm.summarize(rows)
    assert {"case", "mode", "seconds", "points"} <= set(s.columns) and (s["runs"] == 2).all()


class _FakeClient:
    """Serves one local file as the remote metadata file of every granule (no network)."""

    def __init__(self, path):
        self.path = path

    def listdir_attr(self, d):
        return [("metadata_L1_merged.nc", self.path.stat().st_size, False)]

    def size(self, p):
        return self.path.stat().st_size

    def open(self, p, mode="rb"):
        return open(self.path, mode)

    def download(self, p, local, progress=False):
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(self.path.read_bytes())
        return local

    def close(self):
        pass


def test_remote_cases_with_fake_server(tmp_path, monkeypatch):
    from contextlib import contextmanager

    f = tmp_path / "metadata_L1_merged.nc"
    _make(f)
    entries, meta = build_track_index(f)
    g = bm.granule_from_id("HG1_L1_20260801_H00")
    ti.save(ti.index_path(tmp_path / "idx", g), entries,
            {**meta, "granule_id": g.id, "file_size": f.stat().st_size})
    sessions = []

    @contextmanager
    def fake_session(settings):
        sessions.append(1)
        yield _FakeClient(f), 0.0

    monkeypatch.setattr(bm, "_session", fake_session)
    rec = bm.Recorder(tmp_path / "r.csv", echo=False)
    env = bm.run_remote(rec, None, [g.id], bm.aoi_boxes((32.0, 39.0), (4.0,)), 1, tmp_path / "idx",
                        ddm_counts=(1,), ddm_box=(25.5, 35.7, 45.0, 42.2))
    rec.close()
    df = pd.DataFrame(rec.rows)
    rd = df[df["case"] == "remote_read"]
    assert len(rd) == 4 and set(rd["status"]) == {"done"}
    assert set(rd[rd["aoi"] == "box4"]["n_points"]) == {20}
    assert "index=complete" in rd[rd["mode"] == "index"]["message"].iloc[0]
    assert df[df["case"] == "download"]["status"].tolist() == ["done"]
    assert df[df["case"] == "remote_ddm"]["status"].tolist() == ["failed"]   # no DDM file served
    assert "rtt_ms" in env and len(sessions) == 1 + 4 + 1 + 1               # listing, reads, download, DDM
