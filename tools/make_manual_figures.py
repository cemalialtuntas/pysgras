"""Diagrams of the User Manual, written as SVG (web pages) and PDF (PDF manual) into docs/assets/manual/.

Usage: python tools/make_manual_figures.py [name ...] [--out FOLDER] [--png]

Names: workflow, extraction, remote-reading, data-model (default: all). --png also writes a PNG preview.
Drawn with matplotlib only (boxes, text, arrows), in millimetres; Arial (Liberation Sans where Arial is
missing), 7 to 9 pt at the final size, no title inside the figures. The style follows Fig. 1 of the paper.
"""

# ruff: noqa: E501

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
                     "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
                     "svg.hashsalt": "pysgras-manual"})

OUT = Path(__file__).resolve().parents[1] / "docs" / "assets" / "manual"
INK, LINE, MUTED = "#191919", "#444444", "#555555"
BLUE, ORANGE, GREY, WHITE = "#dbe8f6", "#fde3d3", "#eeeeee", "#ffffff"
EDGE_BLUE, EDGE_ORANGE, EDGE_GREY = "#257de0", "#e0621f", "#777777"
CMD = "#1f5fa8"                                   # colour of command names
TITLE_PT, BODY_PT, SMALL_PT, STEP = 9.0, 8.0, 7.0, 3.55


def canvas(width_mm, height_mm):
    fig = plt.figure(figsize=(width_mm / 25.4, height_mm / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width_mm)
    ax.set_ylim(height_mm, 0)                     # y grows downward, like a page
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, title, lines=(), fill=WHITE, edge=LINE, module=None, commands=None, lw=0.9,
        align="left"):
    """A rounded box with a bold title, an optional module name (italic), text lines and a command line."""
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.4", facecolor=fill,
                                edgecolor=edge, linewidth=lw))
    tx, ha = (x + 2.0, "left") if align == "left" else (x + w / 2, "center")
    ty = y + 2.2
    if title:
        ax.text(tx, ty, title, fontsize=TITLE_PT, fontweight="bold", color=INK, ha=ha, va="top")
        ty += STEP + 0.5
    if module:
        ax.text(tx, ty, module, fontsize=SMALL_PT, color=MUTED, ha=ha, va="top", style="italic")
        ty += STEP - 0.2
    for s in lines:
        ax.text(tx, ty, s, fontsize=BODY_PT, color=INK, ha=ha, va="top")
        ty += STEP
    if commands:
        ax.text(tx, y + h - 1.6, commands, fontsize=SMALL_PT, color=CMD, ha=ha, va="bottom")
    return (x, y, w, h)


def arrow(ax, p, q, ls="-", color=LINE, rad=0.0, lw=1.0):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=9, linewidth=lw, color=color,
                                 linestyle=ls, shrinkA=0, shrinkB=0, connectionstyle=f"arc3,rad={rad}"))


def path(ax, pts, color=LINE, ls="-", lw=1.0):
    """Polyline whose last segment ends in an arrow head."""
    xs, ys = zip(*pts[:-1], strict=True)
    ax.plot(xs, ys, color=color, linewidth=lw, linestyle=ls, solid_joinstyle="miter", solid_capstyle="butt")
    arrow(ax, pts[-2], pts[-1], ls=ls, color=color, lw=lw)


def label(ax, x, y, text, size=SMALL_PT, color=MUTED, ha="center", va="center", **kw):
    ax.text(x, y, text, fontsize=size, color=color, ha=ha, va=va, **kw)


def right(b, f=0.5):
    return (b[0] + b[2], b[1] + b[3] * f)


def left(b, f=0.5):
    return (b[0], b[1] + b[3] * f)


def top(b, f=0.5):
    return (b[0] + b[2] * f, b[1])


def bottom(b, f=0.5):
    return (b[0] + b[2] * f, b[1] + b[3])


# ------------------------------------------------------------------------------------------- workflow
def workflow():
    """Main diagram: the parts of the package and how data flow through them."""
    W, H = 174.0, 92.0
    fig, ax = canvas(W, H)
    gap = 5.0
    w = (W - 2.0 - 3 * gap) / 4
    xs = [1.0 + i * (w + gap) for i in range(4)]

    st = box(ax, xs[0], 1, w, 12.5, "Settings", ["pysgras.toml, environment"], fill=GREY, edge=EDGE_GREY)
    box(ax, xs[1], 1, W - 1 - xs[1], 12.5, "Interfaces",
        ["command line  pysgras <command>      Python  import pysgras      notebooks 01 to 05"], fill=GREY,
        edge=EDGE_GREY)

    y1, h1 = 18.0, 35.0
    src = box(ax, xs[0], y1, w, h1, "Data sources", ["HydroGNSS server (SFTP):", "L1A_L1B, L2OP-*, L3",
                                                      "local mirror (data/raw)", "sample archives"],
              commands="ls  inventory  get  mirror  sample")
    acc = box(ax, xs[1], y1, w, h1, "Access", ["granule catalog", "SFTP with block cache", "track index",
                                               "manifest (resume)"], fill=BLUE, edge=EDGE_BLUE,
              module="pysgras.access", commands="inspect  index  passes  probe")
    rd = box(ax, xs[2], y1, w, h1, "Readers", ["L1 points (1 Hz)", "coherent channel (25 Hz)", "delay-Doppler maps",
                                               "calibration files, L2 and L3",
                                               "variable maps by version"], fill=BLUE, edge=EDGE_BLUE,
             module="pysgras.missions.hydrognss", commands="read  calib  timecheck")
    tb = box(ax, xs[3], y1, w, h1, "Tables", ["point table (Parquet)", "product tables (Parquet)",
                                              "L3 grids (NetCDF)", "format version stored"], fill=ORANGE,
             edge=EDGE_ORANGE, module="pysgras.pipeline, pysgras.io", commands="extract  join")
    for a, b in ((src, acc), (acc, rd), (rd, tb)):
        arrow(ax, right(a), left(b))
    arrow(ax, bottom(st, 0.75), top(acc, 0.12), ls=(0, (3, 2)), rad=-0.15)

    y2, h2 = 63.0, 28.0
    ref = box(ax, xs[0], y2, w, h2, "Reference data", ["SMAP L3 soil moisture", "USCRN stations",
                                                        "ERA5-Land rainfall"], module="pysgras.reference",
              commands="ref")
    scr = box(ax, xs[1], y2, w, h2, "Screening, gridding", ["area: box, name, polygon",
                                                             "quality flags, presets",
                                                             "EASE-Grid 2.0, 36 to 1 km",
                                                             "cell statistics"], fill=BLUE, edge=EDGE_BLUE,
              module="pysgras.filters, pysgras.grid")
    ana = box(ax, xs[2], y2, w, h2, "Analysis", ["L2 joined to L1", "cell values, region series",
                                                 "matching, agreement", "coverage, revisit"], fill=BLUE,
              edge=EDGE_BLUE, module="pysgras.analysis")
    fg = box(ax, xs[3], y2, w, h2, "Figures", ["ground tracks", "delay-Doppler maps",
                                               "maps, common colour bar"], fill=ORANGE, edge=EDGE_ORANGE,
             module="pysgras.plot")
    for a, b in ((ref, scr), (scr, ana), (ana, fg)):
        arrow(ax, right(a), left(b))
    ym = (y1 + h1 + y2) / 2
    path(ax, [bottom(tb), (bottom(tb)[0], ym), (top(scr)[0], ym), top(scr)])
    arrow(ax, (bottom(rd)[0], ym), top(ana))
    ax.plot([bottom(rd)[0]], [ym], marker="o", markersize=2.2, color=LINE)
    label(ax, (bottom(tb)[0] + top(scr)[0]) / 2 + 12, ym - 1.6, "read_points, read_table", va="bottom")
    return fig


# ----------------------------------------------------------------------------------------- extraction
def extraction():
    """Level 1 extraction: from the granules of a period to one Parquet file per granule."""
    W, H = 174.0, 80.0
    fig, ax = canvas(W, H)
    gap, w, h = 5.0, 54.0, 22.0
    xs = [1.0, 1.0 + w + gap, 1.0 + 2 * (w + gap)]
    y1, y2 = 1.0, 33.0
    b1 = box(ax, xs[0], y1, w, h, "1  Granules of the period", ["4 per day and satellite", "6 hours each",
                                                                  "named by the centre hour"],
             module="pysgras.access.granules_between")
    b2 = box(ax, xs[1], y1, w, h, "2  Track index", ["which tracks cross the area?", "none: marked empty,",
                                                      "no request to the server"], fill=BLUE, edge=EDGE_BLUE,
             module="data/index")
    b3 = box(ax, xs[2], y1, w, h, "3  Worker processes", ["one SFTP session each", "default 4 (--workers)",
                                                           "granules in parallel"], fill=BLUE, edge=EDGE_BLUE,
             module="pysgras.pipeline.run_extract")
    b4 = box(ax, xs[0], y2, w, h, "4  Read in place", ["metadata_L1_merged.nc", "only the crossing tracks",
                                                        "through the block cache"], fill=BLUE, edge=EDGE_BLUE,
             module="mirrored granules: from disk")
    b5 = box(ax, xs[1], y2, w, h, "5  Points in the area", ["box, then polygon cut", "variable map of the",
                                                             "processor version"], fill=BLUE, edge=EDGE_BLUE,
             module="canonical point table")
    b6 = box(ax, xs[2], y2, w, h, "6  Write", ["one Parquet file per granule", "row in _manifest.sqlite:",
                                                "status, points, bytes, time"], fill=ORANGE, edge=EDGE_ORANGE,
             module="mission / satellite / year / month")
    arrow(ax, right(b1), left(b2))
    arrow(ax, right(b2), left(b3))
    ym = (y1 + h + y2) / 2
    path(ax, [bottom(b3), (bottom(b3)[0], ym), (top(b4)[0], ym), top(b4)])
    arrow(ax, right(b4), left(b5))
    arrow(ax, right(b5), left(b6))

    y3, h3, w3 = 65.0, 14.0, (W - 2.0 - 2 * gap) / 3
    label(ax, 1.0, y3 - 3.2, "Modes (--mode)", size=BODY_PT, color=INK, ha="left", fontweight="bold")
    box(ax, 1.0, y3, w3, h3, "remote (default)", ["reads in place on the server,", "mirrored granules from disk"],
        fill=GREY, edge=EDGE_GREY)
    box(ax, 1.0 + w3 + gap, y3, w3, h3, "download", ["copies the metadata file, reads it,", "deletes it (--keep-raw keeps it)"],
        fill=GREY, edge=EDGE_GREY)
    box(ax, 1.0 + 2 * (w3 + gap), y3, w3, h3, "local", ["mirrored granules only,", "no connection to the server"],
        fill=GREY, edge=EDGE_GREY)
    label(ax, W - 1.0, y3 - 3.2, "A second run skips the granules marked done in the manifest.", ha="right")
    return fig


# ------------------------------------------------------------------------------------- remote reading
def remote_reading():
    """Reading a remote HDF5 file through the block cache."""
    W, H = 120.0, 58.0
    fig, ax = canvas(W, H)
    w, gap = 33.0, 9.0
    xs = [1.0, 1.0 + w + gap, 1.0 + 2 * (w + gap)]
    y, h = 1.0, 27.0
    a = box(ax, xs[0], y, w, h, "Reader", ["h5py, netCDF4:", "many small reads", "at many offsets"],
            module="pysgras.missions")
    b = box(ax, xs[1], y, w, h, "Block cache", ["blocks of 128 KiB", "kept in memory;", "fetches only the",
                                                "missing blocks"], fill=BLUE, edge=EDGE_BLUE,
            module="BlockCacheFile")
    c = box(ax, xs[2], y, w, h, "SFTP server", ["requests of 64 KiB,", "several on the way", "at the same time"],
            module="paramiko")
    for p, q, t in ((a, b, "bytes"), (b, c, "blocks")):
        arrow(ax, right(p, 0.45), left(q, 0.45))
        arrow(ax, left(q, 0.70), right(p, 0.70))
        label(ax, (right(p)[0] + left(q)[0]) / 2, y + h * 0.45 - 1.4, "read", va="bottom")
        label(ax, (right(p)[0] + left(q)[0]) / 2, y + h * 0.70 + 1.4, t, va="top")
    ax.text(1.0, 33.0, "Each request waits for its answer (about 70 ms from Istanbul). Read one by one, the",
            fontsize=BODY_PT, color=INK, va="top")
    ax.text(1.0, 33.0 + STEP, "small reads of the HDF5 library would cost one round trip each.",
            fontsize=BODY_PT, color=INK, va="top")
    box(ax, 1.0, 43.0, W - 2.0, 14.0, "Example: one Level 1 metadata file, 17 October 2026",
        ["432 MB on the server; its full structure listed after reading 34 MB (7.9 %) in 41 s.",
         "An extraction reads only the tracks that cross the area (track index)."], fill=GREY, edge=EDGE_GREY)
    return fig


# ----------------------------------------------------------------------------------------- data model
def data_model():
    """Tables of the analysis and the functions that lead from one to the next."""
    W, H = 174.0, 92.0
    fig, ax = canvas(W, H)
    gap = 7.0
    w = (W - 2.0 - 3 * gap) / 4
    xs = [1.0 + i * (w + gap) for i in range(4)]
    h, ya, yb, yc = 23.0, 9.0, 39.0, 68.0
    l1 = box(ax, xs[0], ya, w, h, "Level 1 points", ["one row per second,", "track, signal and", "polarization"],
             fill=ORANGE, edge=EDGE_ORANGE, module="read_points")
    j = box(ax, xs[1], ya, w, h, "L1 with L2", ["keys: satellite,", "granule, track, time"], fill=BLUE,
            edge=EDGE_BLUE, module="join_l2")
    cv = box(ax, xs[2], ya, w, h, "Cell values", ["one row per granule,", "track and grid cell"], fill=BLUE,
             edge=EDGE_BLUE, module="l1_cells, ssm_cells")
    mp = box(ax, xs[3], ya, w, h, "Maps of a period", ["mean and count", "per cell; gaps filled", "for display"],
             fill=BLUE, edge=EDGE_BLUE, module="aggregate, fill_gaps")
    l2 = box(ax, xs[0], yb, w, h, "Level 2 product", ["one row per second", "and track"], fill=ORANGE,
             edge=EDGE_ORANGE, module="read_table")
    rs = box(ax, xs[3], yb, w, h, "Region time series", ["one value per day", "or pass direction"], fill=BLUE,
             edge=EDGE_BLUE, module="region_series")
    rf = box(ax, xs[0], yc, w, h, "Reference data", ["SMAP cells, USCRN", "stations, ERA5-Land"],
             module="pysgras.reference")
    mt = box(ax, xs[2], yc, w, h, "Matched pairs", ["cell value and the", "nearest reference", "value of the day"],
             fill=BLUE, edge=EDGE_BLUE, module="match_grid, match_stations")
    me = box(ax, xs[3], yc, w, h, "Agreement", ["bias, RMSD, unbiased", "RMSD, correlation, N"], fill=ORANGE,
             edge=EDGE_ORANGE, module="metrics, metrics_table")
    arrow(ax, right(l1), left(j))
    path(ax, [right(l2), (xs[1] - gap / 2, right(l2)[1]), (xs[1] - gap / 2, ya + h * 0.8), left(j, 0.8)])
    arrow(ax, right(j), left(cv))
    arrow(ax, right(cv), left(mp))
    path(ax, [bottom(cv, 0.8), (bottom(cv, 0.8)[0], yb + h / 2), left(rs)])
    arrow(ax, bottom(cv, 0.4), top(mt, 0.4))
    arrow(ax, right(rf), left(mt))
    arrow(ax, right(mt), left(me))
    lane = 4.6                                     # Level 1 points straight to the cell values
    path(ax, [top(l1, 0.5), (top(l1, 0.5)[0], lane), (top(cv, 0.3)[0], lane), top(cv, 0.3)], ls=(0, (3, 2)))
    label(ax, (top(l1, 0.5)[0] + top(cv, 0.3)[0]) / 2, lane - 0.8, "without Level 2", va="bottom")
    return fig


FIGURES = {"workflow": workflow, "extraction": extraction, "remote-reading": remote_reading,
           "data-model": data_model}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("names", nargs="*", default=list(FIGURES), help="figures to draw (default: all)")
    ap.add_argument("--out", type=Path, default=OUT, help="output folder (default docs/assets/manual)")
    ap.add_argument("--png", action="store_true", help="also write a PNG preview (300 dpi)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name in args.names:
        fig = FIGURES[name]()
        for ext in ("svg", "pdf") + (("png",) if args.png else ()):
            meta = {"svg": {"Date": None}, "pdf": {"CreationDate": None}}.get(ext)   # same file on every run
            fig.savefig(args.out / f"{name}.{ext}", dpi=300, metadata=meta)
        plt.close(fig)
        print(f"written {args.out / name}.svg and .pdf")


if __name__ == "__main__":
    main()
