"""Local mirror: lookup, fetch with a fake server, and extraction from mirrored files only."""

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest

from pysgras.access import mirror
from pysgras.access.catalog import Granule
from pysgras.config import Settings
from pysgras.filters.spatial import AOI
from pysgras.pipeline.runner import run_extract
from tests.test_coherent import BOX, _add_coherent
from tests.test_l1_reader import _make

G = Granule(pd.Timestamp("2026-08-01").date(), 0, 1)        # synthetic epochs are 2026-08-01 01:00


def _mirrored(root: Path, coherent: bool = False) -> Path:
    d = root / G.id
    d.mkdir(parents=True)
    f = d / "metadata_L1_merged.nc"
    _make(f)
    if coherent:
        _add_coherent(f)
    return f


def test_find_local_and_status(tmp_path):
    f = _mirrored(tmp_path)
    (tmp_path / G.id / "directSignalPowerL1E1.nc.part").write_bytes(b"x")   # partial: ignored
    (tmp_path / "not_a_granule").mkdir()
    assert mirror.find_local(tmp_path, G) == f
    assert mirror.find_local(tmp_path, G, "direct_l1") is None
    assert mirror.find_local("", G) is None
    assert [g.id for g in mirror.local_granules(tmp_path)] == [G.id]
    st = mirror.status(tmp_path)
    assert st["granule_id"].tolist() == [G.id] and bool(st["l1_metadata"].iloc[0])
    assert st["files"].iloc[0] == 1
    assert mirror.expand_kinds(["calibration", "direct_l1"])[:2] == ["direct_l1", "direct_l5"]
    with pytest.raises(ValueError):
        mirror.expand_kinds(["nonsense"])


class _Server:
    def __init__(self, files):
        self.files = files            # name -> bytes
        self.downloads = 0

    def listdir_attr(self, d):
        return [(n, len(b), False) for n, b in self.files.items()]

    def download(self, path, local, progress=False):
        local = Path(local)
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(self.files[path.rsplit("/", 1)[-1]])
        self.downloads += 1
        return local


def test_fetch_downloads_only_what_is_missing(tmp_path):
    srv = _Server({"metadata_L1_merged.nc": b"m" * 10, "directSignalPowerL1E1.nc": b"d" * 5})
    r = {x["kind"]: x["status"] for x in mirror.fetch(srv, G, ["l1", "direct_l1", "direct_l5"], tmp_path)}
    assert r == {"l1_metadata": "downloaded", "direct_l1": "downloaded", "direct_l5": "missing"}
    r2 = {x["kind"]: x["status"] for x in mirror.fetch(srv, G, ["l1", "direct_l1"], tmp_path)}
    assert r2 == {"l1_metadata": "present", "direct_l1": "present"} and srv.downloads == 2
    (tmp_path / G.id / "metadata_L1_merged.nc").write_bytes(b"short")        # wrong size: fetched again
    mirror.fetch(srv, G, ["l1"], tmp_path)
    assert srv.downloads == 3


@pytest.mark.parametrize("mode", ["local", "remote"])
def test_extract_from_mirror(tmp_path, mode):
    _mirrored(tmp_path / "mirror", coherent=True)
    s = Settings(mirror_dir=str(tmp_path / "mirror"), index_dir="", workers=1)   # no SFTP user: no server
    out = tmp_path / "points"
    counts = run_extract("2026-08-01", "2026-08-01", AOI.from_bbox(BOX), out, (1,), settings=s, mode=mode,
                         index_dir=None)
    assert counts["done"] == 1
    assert counts["failed"] == (0 if mode == "local" else 3)      # remote: 3 unmirrored, no server
    if mode == "local":
        assert counts["not_mirrored"] == 3
    files = list(out.rglob(f"{G.id}.parquet"))
    assert len(files) == 1 and pq.read_table(files[0]).num_rows == 20
    cc_out = tmp_path / "cc"
    c2 = run_extract("2026-08-01", "2026-08-01", AOI.from_bbox(BOX), cc_out, (1,), settings=s, mode="local",
                     index_dir=None, table="coherent", channels=(0,))
    t = pq.read_table(next(cc_out.rglob(f"{G.id}.parquet"))).to_pandas()
    assert c2["done"] == 1 and len(t) == 125 and set(t["channel"]) == {0}
    assert "coherence_coef" in t and "reflectivity" not in t            # not forced to the 1 Hz schema
