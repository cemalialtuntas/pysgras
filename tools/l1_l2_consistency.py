"""L1 vs L2 consistency report on local granules (M3 step 10).

Compares the five L2 products of a granule with the L1 merged file of the same granule: matching rows
(track id and time), positions, the L1b flags copied into L2 FT, the PSR peak offset in L2 SI, the NOC
QC and sea-ice flags in L2 SWS, the SSM cell reflectivity against the L1 points of the cell, and the
SI 25 Hz table against the L1 coherent channel 0. Needs only local files.

Usage:
    python tools/l1_l2_consistency.py --out docs/reference/hydrognss/notes/11_l1_l2_consistency_tables.md \
        HG1_20260801_H06 HG1_20260615_H06

Granule ``HG1_20260801_H06`` reads ``data/raw/HG1_L1_20260801_H06/metadata_L1_merged.nc`` and the L2 files
in ``data/samples/l2/<product>/HG1_20260801_H06/`` (or the mirror folders ``data/raw/HG1_L2-<P>_...``).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from pysgras.analysis.join import join_l2
from pysgras.grid.ease2 import get_grid
from pysgras.missions.hydrognss.flags import BIT
from pysgras.missions.hydrognss.l1 import read_l1_metadata
from pysgras.missions.hydrognss.l2 import read_l2

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "SSM": "L2OP-SSM.nc",
    "FT": "L2OP-FT.nc",
    "SI": "L2OP_SI.nc",
    "FB": "L2OP-FB.nc",
    "SWS": "L2OP_SWS.nc",
}


def find_l2(key: str, product: str) -> Path | None:
    sat, rest = key.split("_", 1)
    for p in (
        ROOT / f"data/samples/l2/{product}/{key}/{FILES[product]}",
        ROOT / f"data/raw/{sat}_L2-{product}_{rest}/{FILES[product]}",
    ):
        if p.exists():
            return p
    return None


def bit(q: pd.Series, name: str) -> np.ndarray:
    return ((q.to_numpy(dtype="uint64") >> np.uint64(BIT[name])) & np.uint64(1)).astype(bool)


def pct(x) -> str:
    return f"{100 * float(x):.2f}"


def match_table(l1: pd.DataFrame, l2s: dict[str, pd.DataFrame]) -> list[dict]:
    rows = []
    epochs = l1.drop_duplicates(["track_id", "time"])
    for prod, l2 in l2s.items():
        r = {
            "product": prod,
            "version": l2["product_version"].iloc[0],
            "l1_behind": l2["l1_version"].iloc[0],
            "l2_rows": len(l2),
            "l1_epochs": len(epochs),
        }
        for tol in (None, "0.5s"):
            st: dict = {}
            out = join_l2(epochs, l2, prefix="x_", tolerance=tol, stats=st)
            hit = out[out["x_matched"]]
            r["matched_exact" if tol is None else "matched_0.5s"] = len(hit)
            if tol is None:
                d = hit["x_dist_km"].to_numpy(float)
                r["dist_km_median"] = float(np.median(d)) if d.size else np.nan
                r["dist_km_max"] = float(np.max(d)) if d.size else np.nan
        rows.append(r)
    return rows


def flag_table(l1: pd.DataFrame, l2: pd.DataFrame, pairs: list[tuple[str, str, str]]) -> list[dict]:
    """Agreement (%) of L2 columns with L1 flags or values, one column per L1 channel.

    kind 'bit': L2 boolean vs an L1 qflags bit; 'notbit': L2 boolean vs NOT the bit; 'value': equal values.
    """
    joined = {int(ch): (g, join_l2(g, l2, prefix="x_")) for ch, g in l1.groupby("channel")}
    rows = []
    for l2col, l1name, kind in pairs:
        r = {"l2 column": l2col, "l1": ("not " if kind == "notbit" else "") + l1name}
        for ch, (g, out) in joined.items():
            m = out[out["x_matched"]]
            a = m[f"x_{l2col}"]
            ok = np.array(a.notna(), dtype=bool)  # own copy (pandas copy-on-write)
            if kind == "value":
                b = pd.to_numeric(m[l1name], errors="coerce").to_numpy(float)
                ok = ok & np.isfinite(b)
                av = a.to_numpy(dtype=float)[ok]
                agree = np.mean(av == b[ok]) if ok.any() else np.nan
            else:
                bb = bit(m["qflags"], l1name)
                bb = ~bb if kind == "notbit" else bb
                av = a.to_numpy()[ok].astype(bool)
                agree = np.mean(av == bb[ok]) if ok.any() else np.nan
            label = f"ch{ch} {g['signal'].iloc[0]} {g['pol'].iloc[0]}"
            r[label] = "" if np.isnan(agree) else pct(agree)
        if kind != "value":
            m0 = joined[min(joined)][1]
            v = m0.loc[m0["x_matched"], f"x_{l2col}"].dropna()
            r["l2 true %"] = pct(np.mean(v.astype(bool))) if len(v) else ""
        rows.append(r)
    return rows


def sws_qc(l1: pd.DataFrame, sws: pd.DataFrame) -> dict:
    """How the SWS QC flag relates to the NOC PX QC flag of L1 LHCP (channel 0)."""
    g = l1[l1["channel"] == 0]
    m = join_l2(g, sws, prefix="x_")
    m = m[m["x_matched"]]
    sws_ok = m["x_qc_pass"].fillna(False).to_numpy(bool)
    px_ok = ~bit(m["qflags"], "px_qc_fail")
    return {
        "rows": len(m),
        "sws_qc_pass_pct": pct(sws_ok.mean()),
        "l1_px_pass_pct": pct(px_ok.mean()),
        "px_pass_given_sws_pass_pct": pct(px_ok[sws_ok].mean()) if sws_ok.any() else "",
        "sws_pass_given_px_pass_pct": pct(sws_ok[px_ok].mean()) if px_ok.any() else "",
        "sws_pass_over_land_pct": pct(np.mean(m.loc[sws_ok, "coast_km"].to_numpy(float) < 0))
        if sws_ok.any() and "coast_km" in m
        else "",
    }


def ssm_cells(l1: pd.DataFrame, ssm: pd.DataFrame) -> dict:
    """SSM cell reflectivity vs the mean linear L1b reflectivity of the L1 LHCP points in the cell."""
    g = get_grid("ease2-25km")
    l1c = l1[(l1["signal"].astype(str) == "L1") & (l1["pol"].astype(str) == "LHCP")].copy()
    l1c["cell"] = g.cell_id(l1c["sp_lon"].to_numpy(), l1c["sp_lat"].to_numpy())
    s = ssm[ssm["refl_lhcp_db"].notna()].copy()
    s["cell"] = g.cell_id(s["sp_lon"].to_numpy(), s["sp_lat"].to_numpy())
    cell2 = s.groupby(["track_id", "cell"]).agg(
        refl_l2=("refl_lhcp_db", "first"),
        n_l2=("n_sp_lhcp", "first"),
        rows=("refl_lhcp_db", "size"),
        distinct=("refl_lhcp_db", "nunique"),
    )
    out = {"cells": len(cell2), "cells_one_value": pct(np.mean(cell2["distinct"] == 1))}
    lin = 10 ** (l1c["reflectivity"].astype(float) / 10)
    lq = bit(l1c["qflags"], "low_quality")
    ls = bit(l1c["qflags"], "low_snr")
    vls = bit(l1c["qflags"], "very_low_snr")
    for name, mask in (
        ("all", np.ones(len(l1c), bool)),
        ("LowOverallQuality=0", ~lq),
        ("VeryLowSNR=0", ~vls),
        ("LowSNR=0", ~ls),
    ):
        agg = (
            l1c[mask]
            .assign(lin=lin[mask])
            .groupby(["track_id", "cell"])
            .agg(lin=("lin", "mean"), n_l1=("lin", "count"))
        )
        j = cell2.join(agg, how="inner")
        d = 10 * np.log10(j["lin"]) - j["refl_l2"]
        out[name] = {
            "cells": len(j),
            "diff_db_median": round(float(d.median()), 3),
            "abs_diff_lt_0.01_pct": pct(np.mean(np.abs(d) < 0.01)),
            "abs_diff_lt_0.5_pct": pct(np.mean(np.abs(d) < 0.5)),
            "corr": round(float(np.corrcoef(10 * np.log10(j["lin"]), j["refl_l2"])[0, 1]), 4),
            "n_equal_pct": pct(np.mean(j["n_l1"].to_numpy() == j["n_l2"].to_numpy(dtype=float))),
        }
    return out


def md(rows: list[dict]) -> str:
    if not rows:
        return "(none)\n"
    cols = list(rows[0])
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        lines.append(
            "| " + " | ".join(f"{r[c]:.4g}" if isinstance(r[c], float) else str(r[c]) for c in cols) + " |"
        )
    return "\n".join(lines) + "\n"


def report(key: str, with_cc: bool = True) -> str:
    t0 = time.perf_counter()
    sat, rest = key.split("_", 1)
    l1_path = ROOT / f"data/raw/{sat}_L1_{rest}/metadata_L1_merged.nc"
    st: dict = {}
    l1 = read_l1_metadata(l1_path, granule_id=f"{sat}_L1_{rest}", sat_id=sat, stats=st)
    l1v = st.get("granule_attrs", {}).get("L1Merge_ProcessorVersion", "?")
    l2s = {p: read_l2(find_l2(key, p)) for p in FILES if find_l2(key, p)}
    out = [f"## {key} (L1Merge on the server {l1v}; L1 rows {len(l1)})\n"]
    out.append("### Matching rows (track id and time)\n")
    out.append(md(match_table(l1, l2s)))
    if "FT" in l2s:
        out.append("\n### L2 FT flags vs L1b flags in L1 qflags (agreement per L1 channel)\n")
        pairs = [(c, c, "bit") for c in ("low_quality", "low_snr", "very_low_snr", "low_agsp")]
        pairs += [(f"{c}_l5", c, "bit") for c in ("low_quality", "low_snr", "very_low_snr", "low_agsp")]
        out.append(md(flag_table(l1, l2s["FT"], pairs)))
    if "SI" in l2s:
        out.append("\n### L2 SI (1 Hz) PSR peak offset vs L1 psr_peak_offset, quality vs L1 psr_bad\n")
        out.append(
            md(
                flag_table(
                    l1,
                    l2s["SI"],
                    [("psr_peak_offset", "psr_peak_offset", "value"), ("si_bad", "psr_bad", "bit")],
                )
            )
        )
    if "SWS" in l2s:
        out.append("\n### L2 SWS QC and sea ice vs NOC PX flags in L1 (px_qc_fail, px_sea_ice)\n")
        out.append(
            md(
                flag_table(
                    l1, l2s["SWS"], [("qc_pass", "px_qc_fail", "notbit"), ("sea_ice", "px_sea_ice", "bit")]
                )
            )
        )
        out.append("\nSWS QC vs NOC PX QC of L1 LHCP:\n\n" + md([sws_qc(l1, l2s["SWS"])]))
    if "SSM" in l2s:
        out.append("\n### L2 SSM cell reflectivity vs L1b reflectivity of the L1 LHCP points in the cell\n")
        s = ssm_cells(l1, l2s["SSM"])
        out.append(
            f"SSM cells with reflectivity (track, EASE-Grid 2.0 25 km cell): {s['cells']}; cells with a "
            f"single value in all their rows: {s['cells_one_value']} %\n\n"
        )
        out.append(md([{"L1 points used": k, **v} for k, v in s.items() if isinstance(v, dict)]))
    if with_cc and "SI" in l2s:
        from pysgras.missions.hydrognss.coherent import read_coherent

        hi = read_l2(find_l2(key, "SI"), table="high")
        hi = hi[["time", "sat_id", "granule_id", "product", "track_id", "sp_lat", "sp_lon"]]
        rows = []
        for ch in (0, 1, 2, 3):  # one channel at a time (memory)
            g = read_coherent(l1_path, granule_id=f"{sat}_L1_{rest}", sat_id=sat, channels=(ch,))
            g = g[["time", "sat_id", "granule_id", "track_id", "channel", "sp_lat", "sp_lon"]]
            sti: dict = {}
            j = join_l2(g, hi, prefix="x_", stats=sti)
            d = j.loc[j["x_matched"], "x_dist_km"].to_numpy(float)
            rows.append(
                {
                    "cc_channel": ch,
                    "cc_rows": len(g),
                    "si_high_rows": len(hi),
                    "matched": sti["matched"],
                    "si_rows_matched_pct": pct(sti["matched"] / max(len(hi), 1)),
                    "dist_km_max": float(d.max()) if d.size else np.nan,
                }
            )
            del g, j
        out.append("\n### L2 SI 25 Hz table vs L1 coherent channel samples (exact track id and time)\n")
        out.append(md(rows))
    out.append(f"\n(read and compared in {time.perf_counter() - t0:.0f} s)\n")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("granules", nargs="+", help="keys such as HG1_20260801_H06")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-coherent", action="store_true")
    a = ap.parse_args()
    text = "# L1 vs L2 consistency tables (generated by tools/l1_l2_consistency.py)\n\n" + "\n".join(
        report(k, not a.no_coherent) for k in a.granules
    )
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
