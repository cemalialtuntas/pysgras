"""Seekable file objects for partial (HDF5) reads over SFTP.

HDF5 issues many small reads at scattered offsets. Over a high-latency SFTP
link each read costs one round trip (about 70 ms to the HydroGNSS server), so
reading headers alone can take minutes. ``BlockCacheFile`` turns those reads
into a few large, pipelined block requests and keeps recent blocks in an LRU
cache. Counters report requests, bytes and time, so the cost of an access
pattern can be measured.
"""

from __future__ import annotations

import time
from collections import OrderedDict

__all__ = ["BlockCacheFile", "CountingFile"]


class BlockCacheFile:
    """Read-only, seekable file object that reads a remote file in large cached blocks.

    ``f`` is an open remote file (an SFTP file with ``readv``, or any seekable file object). Reads are
    served from blocks of ``block_size`` bytes; missing blocks are requested together and the last
    ``max_blocks`` blocks stay in memory. Pass the object to ``h5py.File`` to read parts of a file
    without downloading it. ``counters()`` reports the requests and bytes that the reads cost.
    """

    def __init__(self, f, block_size: int = 1 << 20, max_blocks: int = 128, size: int | None = None,
                 max_concurrent: int = 64):
        self._f = f
        self.block_size = int(block_size)
        self.max_blocks = int(max_blocks)
        self.max_concurrent = max_concurrent
        self._cache: OrderedDict[int, bytes] = OrderedDict()
        self._pos = 0
        self.size = int(size) if size is not None else self._remote_size()
        self.n_calls = 0      # read() calls from the consumer (h5py)
        self.n_requests = 0   # contiguous ranges fetched from the server
        self.n_bytes = 0      # bytes transferred
        self.t_read = 0.0

    # ------------------------------------------------------------ helpers --
    def _remote_size(self) -> int:
        try:
            return int(self._f.stat().st_size)
        except Exception:
            self._f.seek(0, 2)
            return int(self._f.tell())

    def _read_ranges(self, ranges: list[tuple[int, int]]) -> list[bytes]:
        t0 = time.perf_counter()
        if hasattr(self._f, "readv"):  # paramiko: pipelined requests
            try:
                out = list(self._f.readv(ranges, max_concurrent_prefetch_requests=self.max_concurrent))
            except TypeError:  # paramiko < 3.3
                out = list(self._f.readv(ranges))
        else:
            out = []
            for off, length in ranges:
                self._f.seek(off)
                out.append(self._f.read(length))
        self.t_read += time.perf_counter() - t0
        self.n_requests += len(ranges)
        self.n_bytes += sum(len(b) for b in out)
        return out

    def _fetch(self, first: int, last: int) -> None:
        missing = [b for b in range(first, last + 1) if b not in self._cache]
        if not missing:
            return
        runs: list[list[int]] = [[missing[0], missing[0]]]
        for b in missing[1:]:
            if b == runs[-1][1] + 1:
                runs[-1][1] = b
            else:
                runs.append([b, b])
        bs = self.block_size
        ranges = [(r0 * bs, min((r1 + 1) * bs, self.size) - r0 * bs) for r0, r1 in runs]
        for (r0, _), data in zip(runs, self._read_ranges(ranges), strict=True):
            for k in range(0, len(data), bs):
                self._cache[r0 + k // bs] = data[k:k + bs]
        while len(self._cache) > self.max_blocks:
            self._cache.popitem(last=False)

    # ---------------------------------------------------------- file API --
    def read(self, n: int = -1) -> bytes:
        """Read ``n`` bytes from the current position (all remaining bytes for a negative ``n``)."""
        if n is None or n < 0:
            n = self.size - self._pos
        end = min(self._pos + n, self.size)
        if end <= self._pos:
            return b""
        bs = self.block_size
        first, last = self._pos // bs, (end - 1) // bs
        self.n_calls += 1
        if last - first + 1 > self.max_blocks:  # very large read: bypass the cache
            data = self._read_ranges([(self._pos, end - self._pos)])[0]
        else:
            self._fetch(first, last)
            parts = []
            for b in range(first, last + 1):
                blk = self._cache[b]
                self._cache.move_to_end(b)
                s = max(self._pos - b * bs, 0)
                e = min(end - b * bs, len(blk))
                parts.append(blk[s:e])
            data = b"".join(parts)
        self._pos = end
        return data

    def readinto(self, buf) -> int:
        """Read into a writable buffer; returns the number of bytes."""
        data = self.read(len(buf))
        n = len(data)
        memoryview(buf)[:n] = data
        return n

    def seek(self, offset: int, whence: int = 0) -> int:
        """Move the position as ``io`` files do (``whence`` 0, 1 or 2); returns the new position."""
        if whence == 0:
            self._pos = int(offset)
        elif whence == 1:
            self._pos += int(offset)
        elif whence == 2:
            self._pos = self.size + int(offset)
        return self._pos

    def tell(self) -> int:
        """Current position."""
        return self._pos

    def seekable(self) -> bool:
        """Always True."""
        return True

    def readable(self) -> bool:
        """Always True."""
        return True

    def writable(self) -> bool:
        """Always False."""
        return False

    def flush(self) -> None:
        """Nothing to do for a read-only file."""
        pass

    def close(self) -> None:
        """Close the remote file and drop the cached blocks."""
        try:
            self._f.close()
        except Exception:  # pragma: no cover
            pass
        self._cache.clear()

    def counters(self) -> dict:
        """Cost so far: ``calls`` (reads asked by the consumer), ``requests`` sent to the server,
        ``mb_read``, ``read_s``."""
        return {"calls": self.n_calls, "requests": self.n_requests,
                "mb_read": round(self.n_bytes / 1e6, 2), "read_s": round(self.t_read, 1)}

    def stats(self) -> str:
        """The counters as one line of text."""
        c = self.counters()
        return (f"calls={c['calls']} requests={c['requests']} read={c['mb_read']} MB "
                f"read_time={c['read_s']} s")


# Backwards-compatible name used by earlier code: a cache with 1 block per read
CountingFile = BlockCacheFile
