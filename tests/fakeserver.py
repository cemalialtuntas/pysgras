"""A stand-in for the SFTP library in tests: the server is a local folder.

``install(monkeypatch, root)`` replaces the transport and the SFTP session that
``pysgras.access.sftp`` takes from paramiko. Like the HydroGNSS server, the fake one resolves
only absolute paths. Nothing is sent over the network.
"""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import paramiko

from pysgras.access import sftp as sftp_module

STATE = SimpleNamespace(root=None, connects=0, reject=0)


class FakeTransport:
    def __init__(self, address, default_window_size=None):
        self.address = address
        self.active = False

    def connect(self, username=None, password=None, pkey=None):
        STATE.connects += 1
        if STATE.reject > 0:
            STATE.reject -= 1
            raise paramiko.AuthenticationException("too many sessions")
        if password == "wrong":
            raise paramiko.AuthenticationException("bad password")
        self.active = True

    def set_keepalive(self, seconds):
        pass

    def is_active(self):
        return self.active

    def close(self):
        self.active = False


class FakeFile:
    def __init__(self, path: Path):
        self._path = path
        self._f = open(path, "rb")

    def stat(self):
        return SimpleNamespace(st_size=self._path.stat().st_size)

    def readv(self, ranges, max_concurrent_prefetch_requests=None):
        for offset, length in ranges:
            self._f.seek(offset)
            yield self._f.read(length)

    def prefetch(self, size=None, max_concurrent_requests=None):
        pass

    def seek(self, offset, whence=0):
        return self._f.seek(offset, whence)

    def tell(self):
        return self._f.tell()

    def read(self, n=-1):
        return self._f.read(n)

    def close(self):
        self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeSFTP:
    @classmethod
    def from_transport(cls, transport):
        return cls()

    def get_channel(self):
        return SimpleNamespace(settimeout=lambda seconds: None)

    def _local(self, path: str) -> Path:
        if path == ".":
            return STATE.root
        if not path.startswith("/"):                     # as the real server: absolute paths only
            raise FileNotFoundError(path)
        p = STATE.root / path.lstrip("/")
        if not p.exists():
            raise FileNotFoundError(path)
        return p

    def normalize(self, path):
        if path == ".":
            return "/"
        raise FileNotFoundError(path)                # the real server does not resolve these

    def chdir(self, path):
        raise FileNotFoundError(path)

    def getcwd(self):
        return None

    def listdir(self, path="."):
        return [p.name for p in self._local(path).iterdir()]

    def listdir_attr(self, path="."):
        return [SimpleNamespace(filename=p.name, st_size=p.stat().st_size if p.is_file() else 0,
                                st_mode=stat.S_IFDIR if p.is_dir() else stat.S_IFREG)
                for p in self._local(path).iterdir()]

    def stat(self, path):
        p = self._local(path)
        return SimpleNamespace(st_size=p.stat().st_size, st_mode=stat.S_IFDIR if p.is_dir() else stat.S_IFREG)

    def open(self, path, mode="rb"):
        return FakeFile(self._local(path))

    def close(self):
        pass


def install(monkeypatch, root: Path) -> None:
    """Serve ``root`` as the SFTP server for the rest of the test; waiting times are skipped."""
    STATE.root, STATE.connects, STATE.reject = Path(root), 0, 0
    monkeypatch.setattr(sftp_module.paramiko, "Transport", FakeTransport)
    monkeypatch.setattr(sftp_module.paramiko, "SFTPClient", FakeSFTP)
    monkeypatch.setattr(sftp_module.time, "sleep", lambda seconds: None)
    for name in ("PYSGRAS_CONFIG", "PYSGRAS_SFTP_USER", "PYSGRAS_SFTP_PASSWORD", "PYSGRAS_SFTP_HOST",
                 "PYSGRAS_SFTP_ROOT", "PYSGRAS_INDEX_DIR", "PYSGRAS_MIRROR_DIR", "PYSGRAS_WORKERS"):
        monkeypatch.delenv(name, raising=False)
