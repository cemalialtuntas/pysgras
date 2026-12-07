"""SQLite manifest of processed granules, so long runs can resume after a stop."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["Manifest"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS granules (
    granule_id TEXT PRIMARY KEY,
    status     TEXT NOT NULL,      -- done | empty | missing | failed
    n_points   INTEGER,
    bytes      INTEGER,
    seconds    REAL,
    message    TEXT,
    updated    TEXT
)
"""

FINAL = ("done", "empty", "missing")


class Manifest:
    """Record of the granules of an extraction run in a small SQLite file.

    One row per granule with its status (``done``, ``empty``, ``missing`` or ``failed``), point count,
    bytes, seconds and message. A repeated run skips the finished granules. Safe to use from the
    worker threads of one run.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(self.path, check_same_thread=False)
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute(_SCHEMA)
        self._con.commit()

    def finished(self, retry_failed: bool = True) -> set[str]:
        """Ids of the granules that need no further work: done, empty or missing.

        Failed granules are included only when ``retry_failed`` is False.
        """
        states = FINAL if retry_failed else FINAL + ("failed",)
        q = f"SELECT granule_id FROM granules WHERE status IN ({','.join('?' * len(states))})"
        with self._lock:
            return {r[0] for r in self._con.execute(q, states)}

    def mark(self, granule_id: str, status: str, n_points: int = 0, nbytes: int = 0,
             seconds: float = 0.0, message: str = "") -> None:
        """Store or replace the row of one granule."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO granules VALUES (?,?,?,?,?,?,?)",
                (granule_id, status, n_points, nbytes, seconds, message, now),
            )
            self._con.commit()

    def summary(self) -> dict[str, int]:
        """Number of granules per status."""
        with self._lock:
            rows = self._con.execute("SELECT status, COUNT(*) FROM granules GROUP BY status")
            return dict(rows.fetchall())

    def close(self) -> None:
        """Close the file."""
        with self._lock:
            self._con.close()
