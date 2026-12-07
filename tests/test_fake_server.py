"""SFTP client, remote jobs and the server commands against a fake server (a local folder)."""

from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pyarrow.parquet as pq
import pytest

from pysgras.access import trackindex
from pysgras.access.catalog import Granule
from pysgras.access.sftp import SFTPClient, probe
from pysgras.cli import main
from pysgras.config import Settings, load_settings
from pysgras.filters.spatial import AOI
from pysgras.pipeline import extract
from pysgras.pipeline.runner import run_extract
from tests import fakeserver
from tests.test_coherent import BOX
from tests.test_l1_reader import _make

G = Granule(date(2026, 8, 1), 0, 1)                 # the synthetic epochs are 2026-08-01 01:00
META = f"{G.remote_dir}/metadata_L1_merged.nc"
AOI_TEXT = ",".join(str(v) for v in BOX)


@pytest.fixture
def server(tmp_path, monkeypatch):
    root = tmp_path / "server"
    folder = root / G.remote_dir
    folder.mkdir(parents=True)
    _make(folder / "metadata_L1_merged.nc")
    (folder / "directSignalPowerL1E1.nc").write_bytes(b"d" * 3000)
    fakeserver.install(monkeypatch, root)
    monkeypatch.setattr(extract, "_PROC_CLIENT", None)
    cfg = tmp_path / "pysgras.toml"
    cfg.write_text(
        '[sftp]\nhost = "127.0.0.1"\nport = 9\nuser = "u"\npassword = "p"\n'
        f'[run]\nworkers = 1\nwork_dir = "{(tmp_path / "work").as_posix()}"\n'
        f'index_dir = "{(tmp_path / "index").as_posix()}"\n'
        f'mirror_dir = "{(tmp_path / "mirror").as_posix()}"\n',
        encoding="utf-8")
    return SimpleNamespace(root=root, cfg=str(cfg), settings=load_settings(cfg), tmp=tmp_path,
                           meta_bytes=(folder / "metadata_L1_merged.nc").read_bytes())


def test_client_lists_reads_and_reconnects(server):
    with SFTPClient(server.settings) as c:
        assert "HydroGNSS-1" in c.listdir("")
        assert c.listdir(G.remote_dir) == ["directSignalPowerL1E1.nc", "metadata_L1_merged.nc"]
        assert c._mode == "root"                                   # absolute paths, as on the real server
        assert (("directSignalPowerL1E1.nc", 3000, False)) in c.listdir_attr(G.remote_dir)
        assert ("L1A_L1B", 0, True) in c.listdir_attr("HydroGNSS-1")
        assert c.exists(META) and not c.exists("HydroGNSS-1/nothing")
        assert c.size(META) == len(server.meta_bytes)
        with c.open(META) as f:
            assert f.read(4) == server.meta_bytes[:4]
        before = fakeserver.STATE.connects
        c.close()
        c.close()                                                  # twice is fine
        assert c.sftp is not None and fakeserver.STATE.connects == before + 1
    assert SFTPClient(replace(server.settings, sftp_root="/data/")).remote("a/b") == "/data/a/b"
    assert SFTPClient(server.settings).remote("/a/b") == "a/b"
    fresh = SFTPClient(server.settings)
    with pytest.raises(FileNotFoundError):                         # every path strategy is tried
        fresh.listdir("nothing")
    fresh.close()


def test_connect_errors_and_retry(server):
    with pytest.raises(RuntimeError, match="SFTP user not set"):
        SFTPClient(Settings()).connect()
    with pytest.raises(ConnectionError, match="2 attempts"):
        SFTPClient(replace(server.settings, sftp_password="wrong")).connect(attempts=2, backoff=0.0)
    fakeserver.STATE.reject = 2                                    # session limit: two logins rejected
    c = SFTPClient(server.settings).connect()
    assert c.listdir(G.remote_dir)
    c.close()


def test_download_resumes(server):
    out = server.tmp / "dl" / "m.nc"
    with SFTPClient(server.settings) as c:
        assert c.download(META, out, progress=True) == out
        assert out.read_bytes() == server.meta_bytes
        again = server.tmp / "dl" / "again.nc"
        part = again.with_name(again.name + ".part")
        part.write_bytes(server.meta_bytes[:1000])                 # an interrupted download
        c.download(META, again)
        assert again.read_bytes() == server.meta_bytes and not part.exists()
        part.write_bytes(server.meta_bytes + b"x" * 10)            # longer than the file: started again
        c.download(META, again)
        assert again.read_bytes() == server.meta_bytes
        with pytest.raises(FileNotFoundError):
            c.download("HydroGNSS-1/nothing.nc", server.tmp / "dl" / "no.nc")


def test_probe_reports_the_working_mode(server):
    lines = probe(server.settings, "HydroGNSS-1/L1A_L1B")
    assert lines[0].startswith("home")
    assert any(ln.startswith("OK   root") for ln in lines)
    assert any(ln.startswith("FAIL relative") for ln in lines)


def test_remote_job_and_index_job(server):
    out, idx = server.tmp / "points", server.tmp / "index"
    r = extract.remote_job(G, AOI.from_bbox(BOX), str(out), server.settings, index_dir=str(idx))
    assert (r.status, r.n_points) == ("done", 20) and r.stats["requests"] > 0
    files = list(out.rglob(f"{G.id}.parquet"))
    assert len(files) == 1 and pq.read_table(files[0]).num_rows == 20
    far = extract.remote_job(G, AOI.from_bbox((100.0, 0.0, 110.0, 10.0)), str(out), server.settings)
    assert far.status == "empty"
    none = extract.remote_job(Granule(G.day, 6, 1), AOI.from_bbox(BOX), str(out), server.settings)
    assert none.status == "missing"

    first = extract.index_job(G, server.settings, str(idx), force=True)
    assert first.status == "done" and first.n_points == 3          # three tracks in the synthetic file
    second = extract.index_job(G, server.settings, str(idx))
    assert second.message == "already complete"
    assert extract.index_job(Granule(G.day, 12, 1), server.settings, str(idx)).status == "missing"
    hits = trackindex.query(idx, BOX, "2026-08-01", "2026-08-02")
    assert set(hits["granule_id"]) == {G.id} and len(hits) == 2    # the far track is not listed

    fakeserver.STATE.root = server.tmp / "gone"                    # the server disappears
    assert extract._PROC_CLIENT is not None                        # the session of the jobs above
    failed = extract.remote_job(G, AOI.from_bbox(BOX), str(server.tmp / "p2"), server.settings)
    assert failed.status in ("failed", "missing")


def test_download_mode(server):
    out = server.tmp / "points"
    counts = run_extract("2026-08-01", "2026-08-01", AOI.from_bbox(BOX), out, (1,), settings=server.settings,
                         mode="download", index_dir=None, mirror_dir=None)
    assert counts == {"done": 1, "empty": 0, "missing": 3, "failed": 0}
    assert pq.read_table(next(out.rglob(f"{G.id}.parquet"))).num_rows == 20
    assert not list((server.tmp / "work").rglob("*.nc"))           # raw files are removed
    again = run_extract("2026-08-01", "2026-08-01", AOI.from_bbox(BOX), out, (1,), settings=server.settings,
                        mode="download", index_dir=None, mirror_dir=None)
    assert sum(again.values()) == 0                                # all four are in the manifest


def test_server_commands(server, capsys):
    cfg = ["--config", server.cfg]
    day = ["--date", "2026-08-01", "--hour", "0"]
    period = ["--start", "2026-08-01", "--end", "2026-08-01", "--sat", "1"]

    assert main([*cfg, "ls"]) == 0
    assert "HydroGNSS-1" in capsys.readouterr().out
    assert main([*cfg, "ls", G.remote_dir]) == 0
    text = capsys.readouterr().out
    assert "metadata_L1_merged.nc" in text and "[path mode: root]" in text
    assert main([*cfg, "ls", "HydroGNSS-1/nothing"]) == 1
    assert main([*cfg, "probe"]) == 0
    assert "OK   root" in capsys.readouterr().out

    assert main([*cfg, "inventory", *period]) == 0
    assert "present=1 missing=3" in capsys.readouterr().out
    assert main([*cfg, "inventory", *period, "--product", "l2-ssm"]) == 0
    assert "present=0 missing=4" in capsys.readouterr().out

    raw = server.tmp / "raw"
    assert main([*cfg, "get", *day, "--out", str(raw)]) == 0
    assert (raw / G.id / "metadata_L1_merged.nc").read_bytes() == server.meta_bytes
    assert main([*cfg, "get", "--date", "2026-08-01", "--hour", "6", "--out", str(raw)]) == 1

    assert main([*cfg, "inspect", *day]) == 0
    text = capsys.readouterr().out
    assert "REMOTE" in text and "partial read" in text
    assert main([*cfg, "inspect", "--date", "2026-08-01", "--hour", "6"]) == 1
    assert main([*cfg, "inspect"]) == 2
    assert main([*cfg, "timecheck", *day]) == 0

    table = server.tmp / "read.parquet"
    assert main([*cfg, "read", *day, f"--aoi={AOI_TEXT}", "--no-mirror", "--out", str(table)]) == 0
    assert "20 points" in capsys.readouterr().out and pq.read_table(table).num_rows == 20
    assert main([*cfg, "read", "--date", "2026-08-01", "--hour", "6", "--no-mirror"]) == 1
    assert main([*cfg, "read"]) == 2

    assert main([*cfg, "mirror", *period, "--kinds", "l1", "direct_l1"]) == 0
    text = capsys.readouterr().out
    assert "downloaded" in text and (server.tmp / "mirror" / G.id / "directSignalPowerL1E1.nc").is_file()
    assert main([*cfg, "mirror", "--status"]) == 0
    assert G.id in capsys.readouterr().out
    assert main([*cfg, "mirror"]) == 2
    assert main([*cfg, "read", *day, f"--aoi={AOI_TEXT}"]) == 0     # now from the mirrored copy
    assert "reading the mirrored copy" in capsys.readouterr().out

    out = server.tmp / "points"
    assert main([*cfg, "extract", *period, f"--aoi={AOI_TEXT}", "--out", str(out), "--mode", "local"]) == 0
    assert "'done': 1" in capsys.readouterr().out
    out2 = server.tmp / "points_dl"
    assert main([*cfg, "extract", *period, f"--aoi={AOI_TEXT}", "--out", str(out2), "--mode", "download",
                 "--no-index", "--no-mirror"]) == 0
    assert main([*cfg, "extract", *period, f"--aoi={AOI_TEXT}", "--out", str(out), "--table", "low"]) == 2
