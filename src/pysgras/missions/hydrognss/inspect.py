"""Describe the structure of a HydroGNSS NetCDF file (groups, variables, attributes).

Used to confirm native variable names and fill the varmap YAML.
"""

from __future__ import annotations

import netCDF4

__all__ = ["describe", "describe_h5"]


def _var_line(name, v) -> str:
    units = getattr(v, "units", "")
    long_name = getattr(v, "long_name", "") or getattr(v, "description", "")
    shape = getattr(v, "shape", ())
    dims = ",".join(f"{d}={n}" for d, n in zip(v.dimensions, shape, strict=False)) or str(tuple(shape))
    return f"{name:<40s} {str(v.dtype):<8s} ({dims}) [{units}] {long_name}"


def describe(path: str, max_tracks: int = 1, max_attrs: int = 40) -> str:
    """Text listing of a NetCDF file: dimensions, attributes and variables of the root and of the first
    ``max_tracks`` track groups."""
    out: list[str] = []
    with netCDF4.Dataset(path) as nc:
        out.append(f"FILE {path}")
        out.append(f"root dimensions: { {k: len(d) for k, d in nc.dimensions.items()} }")
        out.append("root attributes:")
        for a in list(nc.ncattrs())[:max_attrs]:
            out.append(f"  {a} = {str(nc.getncattr(a))[:100]}")
        out.append("root variables:")
        for n, v in nc.variables.items():
            out.append("  " + _var_line(n, v))
        groups = list(nc.groups)
        out.append(f"root groups: {len(groups)} (first: {groups[:5]})")
        for g in groups[:max_tracks]:
            _describe_group(nc.groups[g], f"/{g}", out, max_attrs, depth=1)
    return "\n".join(out)


def _describe_group(grp, path, out, max_attrs, depth):
    ind = "  " * depth
    out.append(f"{ind}GROUP {path}")
    dims = {k: len(d) for k, d in grp.dimensions.items()}
    if dims:
        out.append(f"{ind}  dimensions: {dims}")
    for a in list(grp.ncattrs())[:max_attrs]:
        out.append(f"{ind}  @{a} = {str(grp.getncattr(a))[:100]}")
    for n, v in grp.variables.items():
        out.append(f"{ind}  " + _var_line(n, v))
    subs = list(grp.groups)
    if subs:
        out.append(f"{ind}  sub-groups: {subs}")
    for s in subs:
        _describe_group(grp.groups[s], f"{path}/{s}", out, max_attrs, depth + 1)


# ------------------------------------------------------------ HDF5 view --
def _fmt_attr(v) -> str:
    import numpy as np

    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    elif isinstance(v, np.ndarray):
        if v.dtype.kind == "S":
            v = [x.decode("utf-8", "replace") for x in v.ravel()[:5]]
        else:
            v = v.ravel()[:5].tolist() if v.size > 1 else v.item()
    return str(v)[:100]


def describe_h5(fileobj, max_tracks: int = 1, max_attrs: int = 40) -> str:
    """Structure of a NetCDF-4/HDF5 file opened from any seekable file object.

    Reads only object headers and attributes, never full data arrays.
    """
    import h5py

    out: list[str] = []
    with h5py.File(fileobj, "r") as f:
        out.append("root attributes:")
        for k in list(f.attrs)[:max_attrs]:
            out.append(f"  {k} = {_fmt_attr(f.attrs[k])}")
        groups = [k for k in f if isinstance(f[k], h5py.Group)]
        dsets = [k for k in f if isinstance(f[k], h5py.Dataset)]
        out.append(f"root datasets: {len(dsets)}")
        for k in dsets:
            out.append("  " + _ds_line(k, f[k]))
        out.append(f"root groups: {len(groups)} (first: {groups[:5]}, last: {groups[-3:]})")
        for g in groups[:max_tracks]:
            _h5_group(f[g], f"/{g}", out, max_attrs, 1)
    return "\n".join(out)


def _ds_line(name, d) -> str:
    units = _fmt_attr(d.attrs["units"]) if "units" in d.attrs else ""
    ln = ""
    for key in ("long_name", "description", "comment"):
        if key in d.attrs:
            ln = _fmt_attr(d.attrs[key])
            break
    fill = _fmt_attr(d.attrs["_FillValue"]) if "_FillValue" in d.attrs else ""
    chunks = d.chunks
    return (f"{name:<40s} {str(d.dtype):<8s} shape={d.shape} chunks={chunks} "
            f"[{units}] fill={fill} {ln}")


def _h5_group(grp, path, out, max_attrs, depth) -> None:
    import h5py

    ind = "  " * depth
    out.append(f"{ind}GROUP {path}")
    for k in list(grp.attrs)[:max_attrs]:
        out.append(f"{ind}  @{k} = {_fmt_attr(grp.attrs[k])}")
    subs = []
    for k in grp:
        obj = grp[k]
        if isinstance(obj, h5py.Dataset):
            out.append(f"{ind}  " + _ds_line(k, obj))
        else:
            subs.append(k)
    if subs:
        out.append(f"{ind}  sub-groups: {subs}")
    for k in subs:
        _h5_group(grp[k], f"{path}/{k}", out, max_attrs, depth + 1)
