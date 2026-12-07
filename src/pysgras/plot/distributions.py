"""Distribution plots (e.g. reflectivity per land-cover class)."""

from __future__ import annotations

import numpy as np

__all__ = ["by_class"]


def by_class(df, value, by, ax=None, order=None, min_count=50, kind="box", label=None):
    """Box plot (or ``kind="violin"``) of ``value`` for each class of the column ``by``.

    Classes with fewer than ``min_count`` values are left out unless ``order`` names the classes. The
    number of values is written above each box. Returns the axis.
    """
    import matplotlib.pyplot as plt

    if ax is None:
        _, ax = plt.subplots(figsize=(8, 4))
    groups = df.groupby(by, observed=True)[value]
    names = order or [k for k, s in groups if s.notna().sum() >= min_count]
    data = [df.loc[df[by] == k, value].dropna().to_numpy() for k in names]
    if kind == "violin":
        ax.violinplot(data, showmedians=True)
    else:
        ax.boxplot(data, showfliers=False)
    ax.set_xticks(np.arange(1, len(names) + 1))
    ax.set_xticklabels([str(n) for n in names], rotation=30, ha="right")
    ax.set_ylabel(label or value)
    for i, d in enumerate(data, start=1):
        ax.annotate(f"n={len(d)}", (i, 1.0), xycoords=("data", "axes fraction"), ha="center",
                    va="bottom", fontsize=7)
    return ax
