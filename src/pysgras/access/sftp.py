"""Thin, robust SFTP wrapper (paramiko) for the HydroGNSS User FTP.

One client per thread. Downloads go to a temporary name and are renamed on
success, so a half-written file is never mistaken for a complete one.
"""

from __future__ import annotations

import logging
import posixpath
import stat
import sys
import time
from pathlib import Path

import paramiko
from paramiko.sftp_file import SFTPFile

from pysgras.config import Settings, load_settings

__all__ = ["SFTPClient"]

log = logging.getLogger(__name__)

_WINDOW = 2**27  # larger SSH window speeds up bulk transfers on high-latency links
_PREFETCH_REQUESTS = 32  # bounded number of outstanding read requests (server friendly)
_CHUNK = 4 * 2**20


class SFTPClient:
    """Connection to the HydroGNSS SFTP server.

    Host, port, user and password come from ``settings`` (default: ``load_settings()``). Use it as a
    context manager, ``with SFTPClient() as client:``, or call ``connect()`` and ``close()``. Paths are
    given relative to the server root, e.g. ``HydroGNSS-1/L1A_L1B/2026-08/01/H06``.
    """

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or load_settings()
        self._transport: paramiko.Transport | None = None
        self._sftp: paramiko.SFTPClient | None = None
        self._home: str = ""
        self._mode: str | None = None  # path strategy that works on this server, see MODES

    # -- connection -------------------------------------------------------
    def connect(self, attempts: int = 6, backoff: float = 15.0) -> SFTPClient:
        """Connect, retrying on authentication / transport errors.

        The HydroGNSS server rejects logins while too many sessions of the same user are open
        (observed above about 4), so an AuthenticationException is retried with backoff.
        """
        s = self.settings
        if not s.sftp_user:
            raise RuntimeError(
                "SFTP user not set. Use pysgras.toml or PYSGRAS_SFTP_USER / PYSGRAS_SFTP_PASSWORD."
            )
        SFTPFile.MAX_REQUEST_SIZE = int(s.sftp_request_kb) * 1024
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                self._connect_once()
                return self
            except (paramiko.AuthenticationException, paramiko.SSHException, OSError) as e:
                last = e
                self.close()
                if isinstance(e, paramiko.AuthenticationException):
                    hint = "login rejected (session limit or wrong credentials)"
                elif "Unable to connect" in str(e) or isinstance(e, (TimeoutError, ConnectionError)):
                    hint = "server unreachable (network, firewall, outage or blocked IP)"
                else:
                    hint = "SSH transport error"
                if attempt < attempts:
                    log.warning("connect failed (%s/%s): %s; %s: %s; retrying in %.0f s",
                                attempt, attempts, hint, type(e).__name__, e, backoff * attempt)
                    time.sleep(backoff * attempt)
        raise ConnectionError(f"could not connect after {attempts} attempts: {last}") from last

    def _connect_once(self) -> None:
        s = self.settings
        transport = paramiko.Transport((s.sftp_host, s.sftp_port), default_window_size=_WINDOW)
        transport.banner_timeout = max(s.sftp_timeout, 120.0)
        transport.auth_timeout = max(s.sftp_timeout, 120.0)
        pkey = None
        if s.sftp_key_file:
            pkey = paramiko.PKey.from_path(s.sftp_key_file) if hasattr(
                paramiko.PKey, "from_path"
            ) else paramiko.RSAKey.from_private_key_file(s.sftp_key_file)
        try:
            transport.connect(username=s.sftp_user, password=s.sftp_password or None, pkey=pkey)
        except Exception:
            transport.close()
            raise
        transport.set_keepalive(30)
        self._transport = transport
        self._sftp = paramiko.SFTPClient.from_transport(transport)
        self._sftp.get_channel().settimeout(s.sftp_timeout)
        try:
            self._home = self._sftp.normalize(".")
        except OSError:
            self._home = ""
        log.debug("connected to %s:%s (home %r, request %s KiB)", s.sftp_host, s.sftp_port,
                  self._home, s.sftp_request_kb)

    def close(self) -> None:
        """Close the session; safe to call twice."""
        for obj in (self._sftp, self._transport):
            try:
                if obj is not None:
                    obj.close()
            except Exception:  # pragma: no cover
                pass
        self._sftp = self._transport = None

    def __enter__(self) -> SFTPClient:
        return self.connect()

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def sftp(self) -> paramiko.SFTPClient:
        """The underlying paramiko SFTP session; reconnects when the connection was lost."""
        if self._sftp is None or self._transport is None or not self._transport.is_active():
            self.close()
            self.connect()
        return self._sftp

    # -- paths ------------------------------------------------------------
    def remote(self, path: str) -> str:
        """Path with the configured server root (``sftp_root``) in front."""
        root = self.settings.sftp_root.strip("/")
        path = path.lstrip("/")
        return posixpath.join("/" + root, path) if root else path

    # -- path strategies ----------------------------------------------------
    # The HydroGNSS server (Nov 2026) resolves only absolute paths ("/HydroGNSS-1/...");
    # relative paths, normalize and chdir fail, and a failed request can leave
    # server-side state behind. "root" is therefore tried first; the others remain as
    # fallbacks on fresh sessions. The first mode that works is kept for this client.
    MODES = ("root", "home", "relative", "normalize", "walk")

    def _path_for(self, mode: str, path: str) -> str:
        p = self.remote(path)
        if not p or p == ".":
            return "."
        if mode == "relative":
            return p
        if mode == "root":
            return p if p.startswith("/") else "/" + p
        if mode == "home":
            return posixpath.join(self._home or "/", p.lstrip("/"))
        if mode == "normalize":
            return self.sftp.normalize(p)
        if mode == "walk":
            self.sftp.chdir(None)
            for part in [x for x in p.split("/") if x]:
                self.sftp.chdir(part)
            return self.sftp.getcwd() or "."
        raise ValueError(mode)

    def _run(self, op, path: str):
        p = self.remote(path)
        if not p or p == ".":
            return op(".")
        if self._mode:
            return op(self._path_for(self._mode, path))
        last: Exception | None = None
        for i, mode in enumerate(self.MODES):
            try:
                result = op(self._path_for(mode, path))
                self._mode = mode
                log.debug("SFTP path mode: %s", mode)
                return result
            except FileNotFoundError as e:
                last = e
                if i < len(self.MODES) - 1:
                    self.close()  # fresh session for the next strategy
        raise FileNotFoundError(f"{path}: {last}") from last

    # -- operations -------------------------------------------------------
    def listdir(self, path: str = "") -> list[str]:
        """Sorted names in a remote folder."""
        return sorted(self._run(self.sftp_listdir, path))

    def sftp_listdir(self, p: str) -> list[str]:
        """Names in a folder given by its resolved server path, unsorted."""
        return self.sftp.listdir(p)

    def listdir_attr(self, path: str = "") -> list[tuple[str, int, bool]]:
        """(name, size_bytes, is_dir) for each entry."""
        attrs = self._run(lambda p: self.sftp.listdir_attr(p), path)
        return sorted(
            (a.filename, int(a.st_size or 0), stat.S_ISDIR(a.st_mode or 0)) for a in attrs
        )

    def exists(self, path: str) -> bool:
        """True if the remote path exists."""
        try:
            self._run(lambda p: self.sftp.stat(p), path)
            return True
        except OSError:
            return False

    def size(self, path: str) -> int:
        """Size of a remote file in bytes."""
        return int(self._run(lambda p: self.sftp.stat(p), path).st_size or 0)

    def open(self, path: str, mode: str = "rb"):
        """Open a remote file object (seekable). Used for partial HDF5 reads."""
        return self._run(lambda p: self.sftp.open(p, mode), path)

    def download(
        self,
        path: str,
        local: str | Path,
        retries: int = 5,
        backoff: float = 20.0,
        progress: bool = False,
    ) -> Path:
        """Chunked download that resumes from the partial file after a failure."""
        local = Path(local)
        local.parent.mkdir(parents=True, exist_ok=True)
        tmp = local.with_name(local.name + ".part")
        last: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                total = self.size(path)
                offset = tmp.stat().st_size if tmp.exists() else 0
                if offset > total:
                    tmp.unlink()
                    offset = 0
                if offset < total:
                    self._fetch(path, tmp, offset, total, progress)
                if tmp.stat().st_size != total:
                    raise OSError(f"size mismatch {tmp.stat().st_size} != {total}")
                tmp.replace(local)
                return local
            except FileNotFoundError:
                raise
            except Exception as e:  # timeouts, dropped sessions; keep the .part file
                last = e
                log.warning("download interrupted (%s/%s) %s: %s: %s", attempt, retries, path,
                            type(e).__name__, e)
                self.close()
                time.sleep(backoff * attempt)
        raise RuntimeError(f"download failed after {retries} attempts: {path}") from last

    def _fetch(self, path: str, tmp: Path, offset: int, total: int, progress: bool) -> None:
        t0 = time.perf_counter()
        last_print = t0
        done = offset
        with self.open(path) as rf, open(tmp, "ab") as lf:
            rf.seek(offset)
            try:
                rf.prefetch(total, max_concurrent_requests=_PREFETCH_REQUESTS)
            except TypeError:  # paramiko < 3.3
                rf.prefetch(total)
            while done < total:
                data = rf.read(min(_CHUNK, total - done))
                if not data:
                    break
                lf.write(data)
                done += len(data)
                now = time.perf_counter()
                if progress and (now - last_print > 2.0 or done >= total):
                    rate = (done - offset) / max(now - t0, 1e-6) / 1e6
                    sys.stderr.write(
                        f"\r  {posixpath.basename(path)}  {done / 1e6:8.1f} / {total / 1e6:.1f} MB"
                        f"  {rate:6.2f} MB/s"
                    )
                    sys.stderr.flush()
                    last_print = now
        if progress:
            sys.stderr.write("\n")


def probe(settings: Settings | None = None, path: str = "HydroGNSS-1/L1A_L1B") -> list[str]:
    """Diagnose how the server resolves paths. Each attempt uses a fresh session."""
    settings = settings or load_settings()
    lines: list[str] = []
    with SFTPClient(settings) as c:
        lines.append(f"home (normalize '.') = {c._home!r}")
        lines.append(f"listdir('.') = {c.sftp.listdir('.')[:10]}")
    parts = [x for x in path.split("/") if x]
    targets = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    for target in targets:
        for mode in SFTPClient.MODES:
            c = SFTPClient(settings)
            try:
                c.connect()
                resolved = c._path_for(mode, target)
                names = c.sftp.listdir(resolved)
                lines.append(f"OK   {mode:<9s} {target!r} -> {resolved!r}: {sorted(names)[:6]}")
            except Exception as e:
                lines.append(f"FAIL {mode:<9s} {target!r}: {type(e).__name__}: {e}")
            finally:
                c.close()
    return lines
