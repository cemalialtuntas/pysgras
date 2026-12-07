"""Grouped descriptive statistics (e.g. reflectivity per land-cover class)."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

__all__ = ["grouped", "monthly"]


def _q(p):
    def f(s):
        return s.quantile(p)

    f.__name__ = f"q{int(p * 100):02d}"
    return f


def grouped(df: pd.DataFrame, value: str, by: Sequence[str]) -> pd.DataFrame:
    """Count, mean, standard deviation, median, 5, 25, 75 and 95 % quantiles and interquartile range of
    ``value`` per group of ``by``."""
    g = df.groupby(list(by), observed=True)[value]
    res = g.agg(["count", "mean", "std", "median", _q(0.05), _q(0.25), _q(0.75), _q(0.95)])
    res["iqr"] = res["q75"] - res["q25"]
    return res.reset_index()


def monthly(df: pd.DataFrame, value: str, by: Sequence[str] = ()) -> pd.DataFrame:
    """The statistics of ``grouped`` per calendar month (UTC, column ``month`` as ``YYYY-MM``) and the
    columns of ``by``."""
    d = df.assign(month=df["time"].dt.tz_convert("UTC").dt.strftime("%Y-%m"))
    return grouped(d, value, ["month", *by])
