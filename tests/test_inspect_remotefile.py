import io

from pysgras.access.remotefile import BlockCacheFile
from pysgras.missions.hydrognss.inspect import describe_h5
from pysgras.missions.hydrognss.l1 import read_l1_metadata
from tests.test_l1_reader import _make, _vm_prefilter_on


def test_block_cache_reads_match_file():
    data = bytes(range(256)) * 1000
    cf = BlockCacheFile(io.BytesIO(data), block_size=1000, max_blocks=4, size=len(data))
    cf.seek(1234)
    assert cf.read(5000) == data[1234:6234]
    cf.seek(-10, 2)
    assert cf.read() == data[-10:]
    cf.seek(1500)
    assert cf.read(10) == data[1500:1510]
    assert cf.n_requests >= 1 and cf.n_bytes > 0


def test_describe_and_read_through_cache(tmp_path):
    f = tmp_path / "m.nc"
    _make(f)
    with open(f, "rb") as raw:
        cf = BlockCacheFile(raw, block_size=4096, max_blocks=64)
        text = describe_h5(cf, max_tracks=1)
    assert "GROUP /000000" in text and "SpecularPointLat" in text and "@PRN" in text
    with open(f, "rb") as raw:
        cf = BlockCacheFile(raw, block_size=4096, max_blocks=64)
        df = read_l1_metadata(cf, varmap=_vm_prefilter_on(), bbox=(25.5, 35.7, 45.0, 42.2))
    assert len(df) == 10
