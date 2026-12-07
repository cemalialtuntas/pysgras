"""Granule catalog: enumerate 6-hour granules and resolve their remote files."""

from __future__ import annotations

import fnmatch
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from pysgras.missions.hydrognss import layout

__all__ = ["find_file", "Granule", "granules_between", "l3_items_between", "L3Item"]


@dataclass(frozen=True, order=True)
class Granule:
    """One 6-hour granule of one satellite: the unit of the Level 1 and Level 2 folders on the server.

    ``day`` and ``hour`` give the centre of the granule (hour 0, 6, 12 or 18 UTC), ``sat`` is 1 or 2,
    ``product`` is the server product (``L1``, ``L2-SSM``, ...).
    """

    day: date
    hour: int  # centre hour: 0, 6, 12, 18
    sat: int  # 1 or 2
    product: str = "L1"
    mission: str = "HydroGNSS"

    @property
    def sat_id(self) -> str:
        """Satellite name used in the tables: ``HG1`` or ``HG2``."""
        return f"HG{self.sat}"

    @property
    def id(self) -> str:
        """Granule identifier, e.g. ``HG1_L1_20260801_H06``; also the name of its mirror folder."""
        return f"{self.sat_id}_{self.product}_{self.day:%Y%m%d}_H{self.hour:02d}"

    @property
    def remote_dir(self) -> str:
        """Folder of the granule on the server."""
        return layout.granule_dir(self.sat, self.product, self.day, self.hour)

    def window(self) -> tuple[datetime, datetime]:
        """Nominal coverage: centre hour +/- 3 h (UTC)."""
        centre = datetime(self.day.year, self.day.month, self.day.day, self.hour, tzinfo=timezone.utc)
        half = timedelta(hours=layout.GRANULE_HALF_WIDTH_H)
        return centre - half, centre + half


@dataclass(frozen=True, order=True)
class L3Item:
    """One L3 file: daily (SSM, FT) or monthly (FB, ``day`` = first of the month)."""

    day: date
    product: str  # "L3-SSM", "L3-FT", "L3-FB"
    mission: str = "HydroGNSS"

    @property
    def monthly(self) -> bool:
        """True for a monthly product (FB)."""
        return self.product in layout.L3_MONTHLY

    @property
    def id(self) -> str:
        """Identifier, e.g. ``L3-SSM_20261001`` (daily) or ``L3-FB_202610`` (monthly)."""
        return f"{self.product}_{self.day:%Y%m}" if self.monthly else f"{self.product}_{self.day:%Y%m%d}"

    @property
    def remote_dir(self) -> str:
        """Folder of the file on the server."""
        return layout.l3_dir(self.product, self.day)

    @property
    def sat_id(self) -> str:
        """Level 3 files combine both satellites: ``HG1,HG2``."""
        return "HG1,HG2"


def l3_items_between(product: str, start: str | date, end: str | date) -> Iterator[L3Item]:
    """L3 files with day (monthly products: month) in [start, end] (inclusive)."""
    d0 = pd.Timestamp(start).date()
    d1 = pd.Timestamp(end).date()
    if product in layout.L3_MONTHLY:
        m = pd.Timestamp(d0.year, d0.month, 1)
        while m.date() <= d1:
            yield L3Item(m.date(), product)
            m = m + pd.offsets.MonthBegin(1)
        return
    d = d0
    while d <= d1:
        yield L3Item(d, product)
        d += timedelta(days=1)


def granules_between(
    start: str | date,
    end: str | date,
    sats: tuple[int, ...] = (1, 2),
    product: str = "L1",
) -> Iterator[Granule]:
    """All granules with centre day in [start, end] (inclusive)."""
    d0 = pd.Timestamp(start).date()
    d1 = pd.Timestamp(end).date()
    d = d0
    while d <= d1:
        for hour in layout.GRANULE_HOURS:
            for sat in sats:
                yield Granule(d, hour, sat, product)
        d += timedelta(days=1)


def find_file(names: list[str], kind: str) -> str | None:
    """Pick the file of a given kind (see layout.FILE_PATTERNS) from a directory listing."""
    patterns = layout.FILE_PATTERNS[kind]
    for pat in patterns:
        hits = sorted(n for n in names if fnmatch.fnmatch(n, pat))
        if hits:
            return hits[0]
    return None
