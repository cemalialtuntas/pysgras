"""Plots of delay-Doppler maps (DDM)."""

from __future__ import annotations

import numpy as np

__all__ = ["ddm_arrays", "ddm_map", "LABEL"]

LABEL = "Power over the noise floor, P / N (dB)"


def ddm_arrays(ddms, index: int = 0) -> dict:
    """Plot arrays of one map of a ``DDMSet`` (``read_ddms``, ``read_remote_ddms``).

    Returns a dict with ``pn_db`` (delay x Doppler, P / N in dB), ``delay_us`` (delay from the specular
    point in microseconds; from the peak row if the tracking point of the map is unknown) and
    ``doppler_hz``. The dict can be passed on as ``ddm_map(**arrays)`` or stored with ``numpy.savez``.
    """
    pn_db = ddms.power_db()[index]
    delay = ddms.delay_ns(relative=True)[index]
    if not np.isfinite(delay).all():
        delay = ddms.delay_ns() - ddms.delay_ns()[int(np.argmax(pn_db.max(axis=1)))]
    return {"pn_db": pn_db, "delay_us": delay / 1000.0, "doppler_hz": ddms.doppler_hz()}


def ddm_map(pn_db, delay_us=None, doppler_hz=None, *, ax=None, cmap: str = "jet", vmin: float | None = 0.0,
            vmax: float | None = None, colorbar: bool = True, label: str = LABEL, title: str | None = None):
    """Draw one delay-Doppler map on an axis; returns the axis.

    ``pn_db``: map as delay x Doppler (rows x columns), e.g. P / N in dB from ``ddm_arrays`` or
    ``DDMSet.power_db()``. ``delay_us`` and ``doppler_hz``: axis values; without them the pixel numbers
    are shown. The Doppler axis is labelled in kHz. ``vmin`` and ``vmax``: colour limits (None: from the
    map). ``colorbar=False`` draws no colour bar, for several maps with one common scale and
    ``pysgras.plot.maps.shared_colorbar``. The colour bar gets an arrow where the map exceeds a limit.
    """
    import matplotlib.pyplot as plt

    z = np.asarray(pn_db, dtype=float)
    if z.ndim != 2:
        raise ValueError(f"one map (delay x Doppler) expected, got shape {z.shape}")
    if ax is None:
        _, ax = plt.subplots(figsize=(4.2, 3.6), constrained_layout=True)
    y = np.arange(z.shape[0]) if delay_us is None else np.asarray(delay_us, dtype=float)
    x = np.arange(z.shape[1]) if doppler_hz is None else np.asarray(doppler_hz, dtype=float) / 1000.0
    m = ax.pcolormesh(x, y, z, cmap=cmap, vmin=vmin, vmax=vmax, shading="nearest", rasterized=True)
    ax.set_xlabel("Doppler pixel" if doppler_hz is None else "Doppler (kHz)")
    ax.set_ylabel("Delay pixel" if delay_us is None else "Delay from the specular point (µs)")
    if title:
        ax.set_title(title, loc="left")
    if colorbar:
        low = vmin is not None and np.nanmin(z) < vmin
        high = vmax is not None and np.nanmax(z) > vmax
        extend = "both" if low and high else "min" if low else "max" if high else "neither"
        ax.figure.colorbar(m, ax=ax, label=label, extend=extend)
    return ax
