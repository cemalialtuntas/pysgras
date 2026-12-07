"""Read individual incoherent DDMs from HydroGNSS ``DDMs.nc`` (local path or file object).

Layout (PDGS Product Manual v5 A.3.2, checked on 2026-08 files): one group per track
("000000", ...), channel groups ``Channel<FE>`` with FE the nadir front end (0 L1/E1 LHCP,
1 L1/E1 RHCP, 2 L5/E5 LHCP, 3 L5/E5 RHCP) and ``Incoherent/DDM`` (uint16, stored as
time x Doppler x delay). The DDM dataset and its time variable are located by shape
(52 delay x 20 Doppler bins) and name, so naming differences do not break the reader.

Scaling: each stored DDM is normalised so that its maximum pixel is 65535. Power counts are
DDM / 65535 x DDMOutputNumericalScaling, with the scaling from ``metadata_L1_merged.nc``
(pass ``metadata=`` to ``read_ddms``). Ratios inside one DDM, e.g. ``normalized()``, do not
need it.

Axes (L1 ATBD 12.0 Appendix B.1): delay row d from the top, Doppler index D = -10..9,
Doppler = D x DopplerResolution - TrackingOffsetDopplerHz. Specular (tracking) row =
TrackingOffsetDelayInPixels - SpecularPathRangeOffset / DelayResolution, about 25 of 52 in
2026 files. See docs/reference/hydrognss/notes/03_ddm.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import h5py
import numpy as np
import pandas as pd

from pysgras.missions.hydrognss.l1 import _attr, to_time

__all__ = ["CHIP_NS", "DDMSet", "DELAY_SPACING_NS", "describe_track", "DOPPLER_SPACING_HZ", "metadata_terms",
           "read_ddms"]

N_DELAY, N_DOPPLER = 52, 20
DDM_FULL_SCALE = 65535.0
# L1b noise box: delay rows from the top down to this many rows above the tracking point
# (L1 ATBD 12.0 3.2.4.2); used by DDMSet.noise_rows() when no explicit row count is given.
NOISE_GUARD_ROWS = 5
FALLBACK_NOISE_ROWS = 10
INCOHERENT_ATTRS = ("DelayResolution", "CodeDelaySpacingSamplesBetweenPixels", "DopplerResolution",
                    "IncoherentIntegrations", "NumberOfDelayPixels", "NumberOfDopplerPixels",
                    "TrackingOffsetDelayNs", "TrackingOffsetDelayInPixels",
                    "TrackingOffsetDopplerHz", "TrackingOffsetDopplerInPixels")

# Nominal ZTC configuration (PDGS Product Manual v5): pixel spacings and code chip lengths
DELAY_SPACING_NS = {"L1": 226.415, "L5": 75.472}
DOPPLER_SPACING_HZ = 125.0
CHIP_NS = {"L1": 977.517, "L5": 97.752}       # GPS L1 C/A and L5 chip lengths
TIME_NAMES = ("IntegrationMidPointTime", "Time", "DDMTime")


@dataclass
class DDMSet:
    """Delay-Doppler maps of one track and channel, as ``read_ddms`` returns them.

    ``ddm`` has the shape (n, delay, Doppler) and ``time`` the n epochs. ``attrs`` holds the attributes
    of the track group (resolutions, tracking offsets). With ``scaled`` True the maps are power counts
    (the stored values times ``scaling``); otherwise they are the stored 16-bit values.
    """

    time: pd.DatetimeIndex
    ddm: np.ndarray                     # (n, delay, doppler); power counts if ``scaled``
    track_id: int
    channel: int
    attrs: dict = field(default_factory=dict)
    path: str = ""
    scaled: bool = False                # True: DDM / 65535 x DDMOutputNumericalScaling applied
    scaling: np.ndarray | None = None   # DDMOutputNumericalScaling per DDM (from metadata)
    sp_range_offset_ns: np.ndarray | None = None  # SpecularPathRangeOffset per DDM (track variable)

    def _res_ns(self) -> float:
        r = self.attrs.get("DelayResolution")
        if r:
            return float(r)
        band = "L5" if "5" in str(self.attrs.get("signal") or "") else "L1"
        return DELAY_SPACING_NS[band]

    def sp_row(self) -> np.ndarray:
        """Tracking (specular) point delay row per DDM (float, row 0 = top). NaN if unknown."""
        off = self.attrs.get("TrackingOffsetDelayInPixels")
        n = len(self.time)
        if off is None:
            return np.full(n, np.nan)
        corr = np.zeros(n) if self.sp_range_offset_ns is None else np.nan_to_num(self.sp_range_offset_ns)
        return float(off) - corr / self._res_ns()

    def noise_rows(self) -> np.ndarray:
        """Rows used for the noise mean per DDM: from the top to NOISE_GUARD_ROWS above the
        tracking point (L1b noise rows; corners and neighbouring DDMs are not used here)."""
        r = self.sp_row()
        k = np.where(np.isfinite(r), np.floor(r) - NOISE_GUARD_ROWS, FALLBACK_NOISE_ROWS)
        return np.clip(k, 1, self.ddm.shape[1]).astype(int)

    def delay_ns(self, relative: bool = False) -> np.ndarray:
        """Delay axis in ns: from row 0 (shape (delay,)), or relative to the tracking point
        per DDM (shape (n, delay), negative = earlier than the specular point)."""
        d = np.arange(self.ddm.shape[1]) * self._res_ns()
        if not relative:
            return d
        return d[None, :] - self.sp_row()[:, None] * self._res_ns()

    def doppler_hz(self) -> np.ndarray:
        """Doppler axis in Hz, D x DopplerResolution - TrackingOffsetDopplerHz, D = -10..9."""
        n = self.ddm.shape[2]
        idx = np.arange(-(n // 2), int(np.floor((n - 0.5) / 2)) + 1)
        res = float(self.attrs.get("DopplerResolution") or DOPPLER_SPACING_HZ)
        return idx * res - float(self.attrs.get("TrackingOffsetDopplerHz") or 0.0)

    def normalized(self, noise_rows: int | None = None) -> np.ndarray:
        """(P - N) / N with N the mean of the top delay rows of each DDM.

        ``noise_rows`` None: rows above the tracking point minus NOISE_GUARD_ROWS
        (``noise_rows()``, about 20 rows in 2026 files; 10 if the tracking point is unknown).
        """
        if noise_rows is not None:
            n = self.ddm[:, :noise_rows, :].mean(axis=(1, 2), keepdims=True)
        else:
            rows = np.arange(self.ddm.shape[1])[None, :, None] < self.noise_rows()[:, None, None]
            n = (np.where(rows, self.ddm, 0.0).sum(axis=(1, 2), keepdims=True)
                 / (rows.sum(axis=(1, 2), keepdims=True) * self.ddm.shape[2]))
        return (self.ddm - n) / n

    def power_db(self, noise_rows: int | None = None, floor_db: float = -30.0) -> np.ndarray:
        """Power over the noise floor, P / N, in dB: 10 log10(normalized() + 1), shape (n, delay, doppler).

        Pixels at or below zero power are set to ``floor_db``. This is the usual quantity for DDM plots
        (``pysgras.plot.ddm.ddm_map``).
        """
        ratio = self.normalized(noise_rows) + 1.0
        return 10.0 * np.log10(np.clip(ratio, 10.0 ** (floor_db / 10.0), None))


def _find_ddm(grp) -> tuple[h5py.Dataset, int, int, int] | None:
    """Return (dataset, time_axis, delay_axis, doppler_axis) of the first 3-D DDM-shaped dataset."""
    stack = [grp]
    while stack:
        g = stack.pop(0)
        for obj in g.values():
            if isinstance(obj, h5py.Group):
                stack.append(obj)
            elif isinstance(obj, h5py.Dataset) and obj.ndim == 3:
                shp = list(obj.shape)
                if N_DELAY in shp and N_DOPPLER in shp:
                    d = shp.index(N_DELAY)
                    p = [i for i, s in enumerate(shp) if s == N_DOPPLER and i != d][0]
                    t = ({0, 1, 2} - {d, p}).pop()
                    return obj, t, d, p
    return None


def _find_time(grp, n: int) -> h5py.Dataset | None:
    cands = []
    g = grp
    while g is not None:
        for name, obj in g.items():
            if isinstance(obj, h5py.Dataset) and obj.ndim == 1 and obj.shape[0] == n:
                score = 0 if name in TIME_NAMES else (1 if "time" in name.lower() else 2)
                if score < 2:
                    cands.append((score, obj))
        g = g.parent if g.name != "/" else None
    cands.sort(key=lambda x: x[0])
    return cands[0][1] if cands else None


def describe_track(source, track_id: int) -> str:
    """Short structure listing of one track group (for checking a new processor version)."""
    out = []
    with h5py.File(source if not isinstance(source, str) else source, "r") as f:
        tg = f[f"{track_id:06d}"]

        def visit(name, obj):
            if isinstance(obj, h5py.Dataset):
                out.append(f"  {name}: {obj.dtype} {obj.shape} chunks={obj.chunks}")
            else:
                out.append(f"  {name}/ attrs={list(obj.attrs)[:8]}")
        tg.visititems(visit)
    return "\n".join(out)


def _nearest(t_ref: pd.DatetimeIndex, want: pd.DatetimeIndex, tolerance_s: float) -> np.ndarray:
    """Index into ``t_ref`` nearest to each ``want`` time; -1 if farther than ``tolerance_s``."""
    if len(t_ref) == 0:
        return np.full(len(want), -1)
    a, w = t_ref.as_unit("ns").asi8, want.as_unit("ns").asi8
    order = np.argsort(a)
    a_s = a[order]
    pos = np.clip(np.searchsorted(a_s, w), 1, max(len(a_s) - 1, 1))
    left = np.clip(pos - 1, 0, len(a_s) - 1)
    right = np.clip(pos, 0, len(a_s) - 1)
    pick = np.where(np.abs(a_s[left] - w) <= np.abs(a_s[right] - w), left, right)
    ok = np.abs(a_s[pick] - w) <= tolerance_s * 1e9
    return np.where(ok, order[pick], -1)


def metadata_terms(metadata, track_id: int, channel: int, times: pd.DatetimeIndex,
                   tolerance_s: float = 0.6) -> dict:
    """DDM scaling and geometry terms from ``metadata_L1_merged.nc`` for given DDM times.

    Returns ``attrs`` (Incoherent group attributes, SamplingFrequency, signal, pol) and per-DDM
    ``scaling`` (DDMOutputNumericalScaling) and ``sp_range_offset_ns`` (SpecularPathRangeOffset),
    NaN where no metadata epoch lies within ``tolerance_s``.
    """
    opened = metadata if not isinstance(metadata, str) else str(metadata)
    n = len(times)
    out = {"attrs": {}, "scaling": np.full(n, np.nan), "sp_range_offset_ns": np.full(n, np.nan)}
    with h5py.File(opened, "r") as f:
        tg = f[f"{track_id:06d}"]
        cg = tg[f"Channel{channel}"]
        ig = cg["Incoherent"]
        out["attrs"] = {k: _attr(ig, k) for k in INCOHERENT_ATTRS}
        out["attrs"].update(SamplingFrequency=_attr(cg, "SamplingFrequency"),
                            signal=_attr(cg, "SignalFrequency"), pol=_attr(cg, "SignalPolarisation"))
        tds = ig.get("IntegrationMidPointTime")
        if tds is None:
            tds = tg.get("IntegrationMidPointTime")
        if tds is None or n == 0:
            return out
        t_meta = to_time(np.asarray(tds[()], dtype="float64"), "datenum")
        k = _nearest(t_meta, times, tolerance_s)
        ok = k >= 0
        if "DDMOutputNumericalScaling" in ig:
            sc = np.asarray(ig["DDMOutputNumericalScaling"][()], dtype="float64")
            out["scaling"][ok] = sc[k[ok]]
        if "SpecularPathRangeOffset" in tg:
            so = np.asarray(tg["SpecularPathRangeOffset"][()], dtype="float64")
            if so.shape[0] == t_meta.shape[0]:
                out["sp_range_offset_ns"][ok] = so[k[ok]]
    return out


def read_ddms(source, track_id: int, channel: int, times=None, *, tolerance_s: float = 0.6,
              max_n: int | None = None, metadata=None) -> DDMSet:
    """Read DDMs of one track/channel, optionally only those nearest to ``times`` (UTC).

    ``channel`` is the front-end number of the group name (``Channel<FE>``).
    ``metadata``: path or file object of the granule ``metadata_L1_merged.nc``. If given, DDMs
    are converted to power counts (DDM / 65535 x DDMOutputNumericalScaling), and the
    tracking-point attributes and SpecularPathRangeOffset are taken from it.
    """
    opened = source if not isinstance(source, str) else str(source)
    with h5py.File(opened, "r") as f:
        tg = f[f"{track_id:06d}"]
        cname = f"Channel{channel}"
        if cname not in tg:
            raise KeyError(f"{cname} not in track {track_id}: {list(tg.keys())}")
        cg = tg[cname]
        found = _find_ddm(cg)
        if found is None:
            raise KeyError(f"no {N_DELAY}x{N_DOPPLER} DDM dataset under {cg.name}")
        ds, ta, da, pa = found
        n_t = ds.shape[ta]
        tds = _find_time(ds.parent, n_t)
        if tds is None:
            raise KeyError(f"no time variable of length {n_t} near {ds.name}")
        t_all = to_time(np.asarray(tds[()], dtype="float64"), "datenum").as_unit("ns")
        if times is None:
            idx = np.arange(n_t if max_n is None else min(n_t, max_n))
        else:
            # explicit ns: pandas >= 3 may parse timestamps at us resolution, and asi8 is unit-bound
            want = pd.DatetimeIndex(pd.to_datetime(times, utc=True)).as_unit("ns")
            pos = np.clip(np.searchsorted(t_all.asi8, want.asi8), 1, n_t - 1)
            left, right = pos - 1, pos
            pick = np.where(np.abs(t_all.asi8[left] - want.asi8) <= np.abs(t_all.asi8[right] - want.asi8),
                            left, right)
            dt = np.abs(t_all.asi8[pick] - want.asi8) / 1e9
            idx = np.unique(pick[dt <= tolerance_s])
        sel = [slice(None)] * 3
        sel[ta] = idx.tolist() if len(idx) else []
        arr = np.asarray(ds[tuple(sel)], dtype="float64") if len(idx) else np.empty((0, N_DELAY, N_DOPPLER))
        if len(idx):
            arr = np.moveaxis(arr, [ta, da, pa], [0, 1, 2])
        attrs = {k: _attr(ds.parent, k) for k in INCOHERENT_ATTRS}
        attrs.update({"dataset": ds.name, "time_dataset": tds.name,
                      "signal": _attr(cg, "SignalFrequency"), "pol": _attr(cg, "SignalPolarisation")})
    d = DDMSet(t_all[idx], arr, track_id, channel, attrs)
    if metadata is not None:
        m = metadata_terms(metadata, track_id, channel, d.time, tolerance_s)
        d.attrs.update({k: v for k, v in m["attrs"].items() if v is not None})
        d.scaling = m["scaling"]
        d.sp_range_offset_ns = m["sp_range_offset_ns"]
        if len(d.time):
            d.ddm = d.ddm / DDM_FULL_SCALE * d.scaling[:, None, None]
            d.scaled = True
    return d
