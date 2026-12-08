"""Command line interface: ``pysgras <command> ...``"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from pysgras import __version__
from pysgras.io import write_table


def _granule(args):
    import pandas as pd

    from pysgras.access.catalog import Granule

    return Granule(pd.Timestamp(args.date).date(), args.hour, args.sat, args.product)


def _varmap(args):
    """Varmap path/name, or a modified copy when --buffer-deg is given."""
    buf = getattr(args, "buffer_deg", None)
    if buf is None:
        return args.varmap
    import copy

    from pysgras.missions.hydrognss.l1 import load_varmap

    vm = copy.deepcopy(load_varmap(args.varmap))
    vm.setdefault("prefilter", {})["buffer_deg"] = float(buf)
    return vm


def _settings(args):
    from dataclasses import replace

    from pysgras.config import load_settings

    s = load_settings(args.config)
    kb = getattr(args, "request_kb", None)
    return replace(s, sftp_request_kb=kb) if kb else s


# ------------------------------------------------------------- commands --
def _cmd_config(args) -> int:
    for k, v in _settings(args).masked().items():
        print(f"{k:<18s} {v}")
    return 0


def _cmd_ls(args) -> int:
    from pysgras.access.sftp import SFTPClient

    with SFTPClient(_settings(args)) as c:
        try:
            entries = c.listdir_attr(args.path)
        except FileNotFoundError as e:
            print(f"not found: {e}")
            return 1
        for name, size, is_dir in entries:
            print(f"{'d' if is_dir else '-'} {size:>14,d}  {name}")
        if args.path:
            print(f"[path mode: {c._mode}]")
    return 0


def _cmd_probe(args) -> int:
    from pysgras.access.sftp import probe

    for line in probe(_settings(args), args.path):
        print(line)
    return 0


def _is_product(code) -> bool:
    return str(code or "").lower().startswith(("l2", "l3"))


def _cmd_inventory_product(args) -> int:
    from pysgras.access.catalog import find_file
    from pysgras.access.sftp import SFTPClient
    from pysgras.pipeline.products import get_spec, items

    spec = get_spec(args.product)
    n_ok = n_miss = total = 0
    with SFTPClient(_settings(args)) as c:
        for it in items(spec, args.start, args.end, tuple(args.sat)):
            try:
                entries = c.listdir_attr(it.remote_dir)
            except (FileNotFoundError, OSError):
                entries = []
            names = [e[0] for e in entries if not e[2]]
            sizes = {e[0]: e[1] for e in entries}
            name = find_file(names, spec.kind)
            if name is None:
                n_miss += 1
                print(f"{it.id:<28s} MISSING")
                continue
            n_ok += 1
            total += sizes[name]
            print(f"{it.id:<28s} {name:<16s} {sizes[name] / 1e6:8.1f} MB")
    print(f"\npresent={n_ok} missing={n_miss} total={total / 1e9:.2f} GB")
    return 0


def _cmd_inventory(args) -> int:
    from pysgras.access.catalog import find_file, granules_between
    from pysgras.access.sftp import SFTPClient

    if _is_product(args.product):
        return _cmd_inventory_product(args)

    n_ok = n_miss = total_bytes = 0
    with SFTPClient(_settings(args)) as c:
        for g in granules_between(args.start, args.end, tuple(args.sat), args.product):
            try:
                entries = c.listdir_attr(g.remote_dir)
            except (FileNotFoundError, OSError):
                entries = []
            names = [e[0] for e in entries if not e[2]]
            sizes = {e[0]: e[1] for e in entries}
            meta = find_file(names, "l1_metadata") if args.product == "L1" else None
            if not entries:
                n_miss += 1
                print(f"{g.id:<26s} MISSING")
                continue
            n_ok += 1
            dir_bytes = sum(sizes.values())
            total_bytes += dir_bytes
            meta_mb = sizes.get(meta, 0) / 1e6 if meta else 0.0
            print(f"{g.id:<26s} files={len(names):<3d} total={dir_bytes / 1e6:9.1f} MB  "
                  f"metadata={meta_mb:7.1f} MB  {meta or '-'}")
    print(f"\npresent={n_ok} missing={n_miss} total={total_bytes / 1e9:.2f} GB")
    return 0


def _cmd_get(args) -> int:
    """Download one file of one granule (no processing), e.g. for local work."""
    from pathlib import Path

    from pysgras.access.sftp import SFTPClient
    from pysgras.pipeline.extract import download_granule

    g = _granule(args)
    with SFTPClient(_settings(args)) as c:
        local, size = download_granule(c, g, Path(args.out), kind=args.kind, progress=True)
    if local is None:
        print(f"not found: {g.remote_dir} ({args.kind})")
        return 1
    print(f"{local}  ({size / 1e6:.1f} MB)")
    return 0


def _cmd_inspect(args) -> int:
    if args.file:
        from pysgras.missions.hydrognss.inspect import describe

        print(describe(args.file, max_tracks=args.tracks))
        return 0
    if not args.date:
        print("give a local FILE or --date/--hour/--sat for a remote granule")
        return 2

    from pysgras.access.remotefile import BlockCacheFile
    from pysgras.access.sftp import SFTPClient
    from pysgras.missions.hydrognss.inspect import describe_h5
    from pysgras.pipeline.extract import remote_metadata_path

    g = _granule(args)
    t0 = time.perf_counter()
    with SFTPClient(_settings(args)) as c:
        path, size = remote_metadata_path(c, g, args.kind)
        if path is None:
            print(f"no {args.kind} file in {g.remote_dir}")
            return 1
        print(f"REMOTE {path} ({size / 1e6:.1f} MB)")
        cf = BlockCacheFile(c.open(path), args.block_kb << 10, size=size)
        try:
            print(describe_h5(cf, max_tracks=args.tracks))
        finally:
            cf.close()
    print(f"\n[partial read: {cf.stats()}, wall={time.perf_counter() - t0:.1f} s, "
          f"{100 * cf.n_bytes / max(size, 1):.2f} % of file]")
    return 0


def _cmd_read_product(args) -> int:
    """Read one L2 or L3 file (local, or fetched into the mirror first) and print a summary."""
    import pandas as pd

    from pysgras.filters.spatial import AOI
    from pysgras.pipeline.products import get_spec, item_for, local_file, read_item

    spec = get_spec(args.product)
    aoi = None if args.aoi == "global" else AOI.parse(args.aoi)
    path = args.file
    if not path:
        if not args.date:
            print("give a local FILE or --date (and --hour/--sat for L2)")
            return 2
        s = _settings(args)
        root = s.mirror_dir or "data/raw"
        it = item_for(spec, args.date, args.hour, args.sat)
        path = local_file(spec, it, root)
        if path is None:
            from pysgras.access import mirror
            from pysgras.access.sftp import SFTPClient

            with SFTPClient(s) as c:
                rec = mirror.fetch(c, it, [spec.kind], root, progress=True)[0]
            if rec["status"] not in ("downloaded", "present"):
                print(f"{it.id}: {rec['status']} {rec.get('message', '')}")
                return 1
            path = local_file(spec, it, root)
        print(f"reading {path}")
    t0 = time.perf_counter()
    st: dict = {}
    obj = read_item(spec, path, aoi, args.table, args.per_channel, args.keep_empty, st)
    wall = time.perf_counter() - t0
    gattrs = st.pop("granule_attrs", {})
    if isinstance(obj, pd.DataFrame):
        with pd.option_context("display.width", 200, "display.max_columns", 40):
            print(obj.head(args.head).to_string())
        print(f"\n{len(obj)} rows | wall {wall:.1f} s")
    else:
        print(obj)
        print(f"\nwall {wall:.1f} s")
    print("stats: " + ", ".join(f"{k}={v}" for k, v in st.items() if k != "warnings"))
    if args.quality and isinstance(obj, pd.DataFrame) and spec.level == 2:
        from pysgras.filters.l2quality import apply_l2, report_l2

        print(f"\nquality preset {args.quality!r}:")
        print(report_l2(obj, args.quality).to_string(index=False))
        print(f"kept {len(apply_l2(obj, args.quality))} of {len(obj)} rows")
    for w in st.get("warnings") or []:
        print(f"WARNING: {w}")
    if gattrs:
        print("file attributes: " + ", ".join(f"{k}={v}" for k, v in gattrs.items()))
    if args.out:
        if isinstance(obj, pd.DataFrame):
            write_table(obj, args.out)
        else:
            from pysgras.pipeline.products import _netcdf_ready

            _netcdf_ready(obj).to_netcdf(args.out)
        print(f"written {args.out}")
    return 0


def _cmd_read(args) -> int:
    """Read one granule (local file, or remote in place) into the canonical table."""
    from pysgras.filters.spatial import AOI, clip
    from pysgras.missions.hydrognss.l1 import read_l1_metadata

    if _is_product(args.product):
        return _cmd_read_product(args)
    aoi = AOI.parse(args.aoi)
    t0 = time.perf_counter()
    stats: dict = {}
    chans = tuple(args.channels) if args.channels else None
    if not args.file and args.date and not args.no_mirror:
        from pysgras.access.mirror import find_local

        local = find_local(_settings(args).mirror_dir, _granule(args))
        if local is not None:
            print(f"reading the mirrored copy {local}")
            args.file = str(local)
    if args.coherent and args.file:
        from pysgras.missions.hydrognss.coherent import read_coherent

        df = read_coherent(args.file, varmap=args.varmap, bbox=aoi.bbox, channels=chans, stats=stats)
        if aoi.geometry is not None and len(df):
            df = clip(df, aoi)
    elif args.coherent and args.date:
        from pysgras.access.sftp import SFTPClient
        from pysgras.pipeline.extract import read_remote_coherent

        g = _granule(args)
        with SFTPClient(_settings(args)) as c:
            df = read_remote_coherent(c, g, aoi, args.varmap, args.block_kb << 10, channels=chans,
                                      stats=stats,
                                      index_dir=None if args.no_index else _settings(args).index_dir)
        if df is None:
            print(f"no metadata file in {g.remote_dir}")
            return 1
    elif args.file:
        df = read_l1_metadata(args.file, varmap=_varmap(args), bbox=aoi.bbox,
                              prefilter=not args.no_prefilter, stats=stats)
        if aoi.geometry is not None and len(df):
            df = clip(df, aoi)
    elif args.date:
        from pysgras.access.sftp import SFTPClient
        from pysgras.pipeline.extract import read_remote_granule

        g = _granule(args)
        with SFTPClient(_settings(args)) as c:
            df = read_remote_granule(c, g, aoi, _varmap(args), args.block_kb << 10,
                                     prefilter=not args.no_prefilter, stats=stats,
                                     index_dir=None if args.no_index else _settings(args).index_dir)
        if df is None:
            print(f"no metadata file in {g.remote_dir}")
            return 1
    else:
        print("give a local FILE or --date/--hour/--sat for a remote granule")
        return 2
    wall = time.perf_counter() - t0

    import pandas as pd

    with pd.option_context("display.width", 200, "display.max_columns", 40):
        print(df.head(args.head).to_string())
    gattrs = stats.pop("granule_attrs", {})
    unit = "coherent samples (25 Hz)" if args.coherent else "points"
    print(f"\n{len(df)} {unit} | wall {wall:.1f} s | {stats}")
    if args.coherent and len(df) and "coherent_flag" in df.columns:
        print(f"coherent_flag = 1 in {100 * (df['coherent_flag'] == 1).mean():.1f} % of the samples")
    if gattrs:
        print("granule attributes: " + ", ".join(f"{k}={v}" for k, v in gattrs.items()))
    if len(df):
        print("\nby signal / pol / gnss_system:")
        print(df.groupby(["signal", "pol", "gnss_system"], observed=True).size().to_string())
        print(f"\ntime range: {df['time'].min()} .. {df['time'].max()}")
    if args.out:
        write_table(df, args.out)
        print(f"written {args.out}")
    return 0


def _cmd_timecheck(args) -> int:
    """UTC vs GPS time check of the datenum time stamps (remote granule)."""
    from pysgras.access.remotefile import BlockCacheFile
    from pysgras.access.sftp import SFTPClient
    from pysgras.missions.hydrognss.l1 import time_reference_check
    from pysgras.pipeline.extract import remote_metadata_path

    if args.file:
        print(time_reference_check(args.file))
        return 0
    g = _granule(args)
    with SFTPClient(_settings(args)) as c:
        path, size = remote_metadata_path(c, g)
        cf = BlockCacheFile(c.open(path), 1 << 20, size=size)
        try:
            for k, v in time_reference_check(cf).items():
                print(f"{k:<22s} {v}")
        finally:
            cf.close()
    return 0


def _cmd_extract(args) -> int:
    from pysgras.filters.spatial import AOI
    from pysgras.pipeline.runner import run_extract

    if _is_product(args.product):
        from pysgras.pipeline.products import run_product_extract

        counts = run_product_extract(
            args.product, args.start, args.end, AOI.parse(args.aoi), args.out, tuple(args.sat),
            settings=_settings(args), table=args.table, per_channel=args.per_channel,
            keep_empty=args.keep_empty, download=args.mode != "local", force=args.force,
            index_dir=None if args.no_index else "settings",
        )
        print(counts)
        return 0 if counts.get("failed", 0) == 0 else 1
    if args.table in ("low", "high"):
        print("--table low/high is for --product l2-si")
        return 2
    counts = run_extract(
        args.start, args.end, AOI.parse(args.aoi), args.out, tuple(args.sat),
        settings=_settings(args), workers=args.workers, varmap=_varmap(args),
        keep_raw=args.keep_raw, mode=args.mode, block_size=args.block_kb << 10,
        index_dir=None if args.no_index else "settings", table=args.table or "points",
        channels=tuple(args.channels) if args.channels else None,
        mirror_dir=None if args.no_mirror else "settings",
    )
    print(counts)
    return 0 if counts.get("failed", 0) == 0 else 1


def _cmd_index(args) -> int:
    from pysgras.access.trackindex import summary
    from pysgras.pipeline.runner import run_index, update_ranges

    s = _settings(args)
    idx = args.index_dir or s.index_dir or "data/index"
    if args.status:
        df = summary(idx)
        if df.empty:
            print(f"no index in {idx}")
            return 0
        print(df.to_string(index=False))
        print(f"\ntotal: {int(df.granules.sum())} granules, {int(df.tracks.sum())} tracks, "
              f"{int(df.complete.sum())} complete ({idx})")
        return 0
    if args.update:
        try:
            ranges = update_ranges(idx, tuple(args.sat), recheck_days=args.recheck_days)
        except ValueError as e:
            print(e)
            return 2
        failed = 0
        for sat, (start, end) in ranges.items():
            print(f"update HG{sat}: {start} .. {end} (recheck {args.recheck_days} days)")
            c = run_index(start, end, (sat,), settings=s, workers=args.workers, index_dir=idx,
                          varmap=_varmap(args), force=args.force, block_size=args.block_kb << 10)
            print(f"HG{sat}: {c}")
            failed += c.get("failed", 0)
        return 0 if failed == 0 else 1
    if not (args.start and args.end):
        print("give --start and --end, or --update, or --status")
        return 2
    counts = run_index(args.start, args.end, tuple(args.sat), settings=s,
                       workers=args.workers, index_dir=idx, varmap=_varmap(args),
                       force=args.force, block_size=args.block_kb << 10)
    print(counts)
    return 0 if counts.get("failed", 0) == 0 else 1


def _cmd_passes(args) -> int:
    """List indexed tracks that may cross an AOI in a period (no server access)."""
    import pandas as pd

    from pysgras.access.trackindex import query
    from pysgras.filters.spatial import AOI

    s = _settings(args)
    idx = args.index_dir or s.index_dir or "data/index"
    end = pd.Timestamp(args.end) + pd.Timedelta(days=1)
    df = query(idx, AOI.parse(args.aoi).bbox, args.start, end,
               sat_id=None if args.sat is None else f"HG{args.sat}")
    if df.empty:
        print(f"no indexed track crosses the AOI in {args.start}..{args.end} (index: {idx})")
        return 0
    cols = [c for c in ("granule_id", "group", "prn", "gnss_system", "n_valid", "t_start", "t_end",
                        "lat_min", "lat_max", "complete") if c in df.columns]
    print(df[cols].sort_values(["granule_id", "group"]).to_string(index=False, max_rows=args.max_rows))
    per = df.groupby("granule_id").size()
    print(f"\n{len(df)} tracks in {len(per)} granules; incomplete granule indexes: "
          f"{int((~df.groupby('granule_id')['complete'].first()).sum())}")
    if args.out:
        df.drop(columns=["path_lat", "path_lon"], errors="ignore").to_csv(args.out, index=False)
        print("written", args.out)
    return 0


def _cmd_benchmark(args) -> int:
    """Time local, index, remote, download and DDM access; CSV rows plus an environment JSON."""
    from pysgras.benchmark import CASES, run, summarize

    cases = tuple(args.cases or CASES)
    bad = set(cases) - set(CASES)
    if bad:
        raise SystemExit(f"unknown cases {sorted(bad)}; choose from {list(CASES)}")
    remote_cases = {"remote", "download", "ddm"} & set(cases)
    s = _settings(args) if remote_cases else None
    idx = args.index_dir or (s.index_dir if s else "") or "data/index"
    out = run(args.out, local=args.local, remote=args.remote, index_dir=idx, center=tuple(args.center),
              sizes=tuple(args.sizes), repeat=args.repeat, repeat_remote=args.repeat_remote, cases=cases,
              ddm_counts=tuple(args.ddm_counts), settings=s)
    import pandas as pd

    rows = pd.read_csv(out, dtype=str, keep_default_na=False).to_dict("records")
    summ = summarize(rows)
    if not summ.empty:
        print("\nmedians:")
        print(summ.to_string(index=False))
    print(f"\nwritten {out} and {out.with_suffix('.json')}")
    return 0


def _cmd_calib(args) -> int:
    """Read L1a calibration files (direct-signal power, blackbody) of a granule folder or files."""
    from pathlib import Path

    import pandas as pd

    from pysgras.missions.hydrognss import calibration as cal

    paths: list[Path] = []
    for p in map(Path, args.paths):
        if p.is_dir():
            paths += sorted(p.glob("directSignalPower*.nc")) + sorted(p.glob("blackbody*.nc"))
        else:
            paths.append(p)
    if not paths:
        print("no calibration files found")
        return 1
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        print("not found: " + ", ".join(missing))
        return 1
    rows = []
    for p in paths:
        try:
            rows.append({"file": p.name, **cal.summary(p)})
        except ValueError as e:
            rows.append({"file": p.name, "kind": f"skipped ({e})"})
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(pd.DataFrame(rows).to_string(index=False))
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        for p in paths:
            kind = cal.file_kind(p)
            if kind == "direct":
                df = cal.read_direct_signal(p, all_vars=args.all_vars)
            elif kind == "blackbody":
                df = cal.read_blackbody(p, all_vars=args.all_vars)
            else:
                continue
            write_table(df, out / f"{p.parent.name}_{p.stem}.parquet")
        print(f"written to {out}")
    return 0


def _cmd_mirror(args) -> int:
    """Copy granule files into the local mirror (resumable), or show its status."""
    import pandas as pd

    from pysgras.access import mirror
    from pysgras.access.catalog import granules_between
    from pysgras.access.sftp import SFTPClient

    s = _settings(args)
    root = args.mirror_dir or s.mirror_dir or "data/raw"
    if args.status:
        df = mirror.status(root)
        print(df.to_string(index=False) if not df.empty else f"mirror {root} is empty")
        if not df.empty:
            print(f"\n{len(df)} granules, {df.mb.sum():.0f} MB in {root}")
        return 0
    if not (args.start and args.end):
        print("give --start and --end (or --status)")
        return 2
    from pysgras.access.catalog import l3_items_between

    kinds = mirror.expand_kinds(args.kinds)
    by_product: dict[str, list[str]] = {}
    for k in kinds:  # L1 kinds share the L1 granule folders; each L2/L3 product has its own
        by_product.setdefault(mirror.kind_product(k), []).append(k)
    rows = []
    with SFTPClient(s) as c:
        for prod, pk in by_product.items():
            if prod.startswith("L3"):
                todo = l3_items_between(prod, args.start, args.end)
            else:
                todo = granules_between(args.start, args.end, tuple(args.sat), prod)
            for g in todo:
                for r in mirror.fetch(c, g, pk, root, progress=args.progress):
                    rows.append(r)
                    if r["status"] in ("downloaded", "failed"):
                        print(f"{r['granule_id']} {r['kind']:<18s} {r['status']:<10s} {r['mb']:8.1f} MB "
                              f"{r['seconds']:6.1f} s", flush=True)
    df = pd.DataFrame(rows)
    if df.empty:
        print("nothing to do")
        return 0
    print("\n" + df.groupby("status").agg(files=("kind", "size"), mb=("mb", "sum")).to_string())
    print(f"mirror: {root}")
    return 0 if not (df["status"] == "failed").any() else 1


def _cmd_join(args) -> int:
    """Add L2 product columns to L1 points (Parquet tables written by extract)."""
    from pysgras.analysis.join import join_l2
    from pysgras.io import read_table

    l1 = read_table(args.l1)
    for c in ("sat_id", "mission"):
        if c in l1:
            l1[c] = l1[c].astype(str)
    if args.signal:
        l1 = l1[l1["signal"].astype(str).isin(args.signal)]
    if args.pol:
        l1 = l1[l1["pol"].astype(str).isin(args.pol)]
    out = l1
    for spec in args.l2:
        head, sep, rest = spec.partition("=")
        # 'ssm=path' gives a prefix; hive paths such as '.../mission=HydroGNSS' do not
        prefix, path = (head, rest) if sep and head.isidentifier() else ("", spec)
        l2 = read_table(path)  # keeps the columns of every product version in the folder
        for c in ("sat_id", "mission"):
            if c in l2:
                l2[c] = l2[c].astype(str)
        st: dict = {}
        out = join_l2(out, l2, prefix=f"{prefix}_" if prefix else None, tolerance=args.tolerance, stats=st)
        print(f"{path}: {st['matched']} of {st['rows']} L1 rows matched ({st['l2_rows']} L2 rows, "
              f"keys {'+'.join(st['keys'])}, prefix {st['prefix']})")
    write_table(out, args.out)
    print(f"written {args.out} ({len(out)} rows, {out.shape[1]} columns)")
    return 0


def _cmd_sample(args) -> int:
    """Install the sample data set of the examples, or list an installed one."""
    from pysgras import sample

    if args.info:
        try:
            i = sample.info(args.dest)
        except FileNotFoundError as e:
            print(e)
            return 1
        state = {True: "complete", False: "INCOMPLETE", None: "no manifest"}[i["complete"]]
        print(i["path"])
        print(f"{i['kind']} sample, version {i['version'] or '-'}, {i['files']} files, "
              f"{i['bytes'] / 1e6:.1f} MB, {state}")
        print(sample.notice(i["path"]))
        for name, d in sorted(i["content"].items()):
            label = "(top level)" if name == "." else name + "/"
            print(f"  {label:<18s} {d['files']:>5d} files {d['bytes'] / 1e6:8.1f} MB")
        return 0
    accept = args.accept_esa_terms
    try:
        try:
            sample.install(args.source, args.dest, force=args.force, progress=print, accept_terms=accept)
        except sample.TermsNotAccepted as e:
            if not sys.stdin.isatty():
                print(f"sample data not installed: {e}")
                return 3
            print(f"This archive holds HydroGNSS data owned by ESA.\nTerms: {sample.TERMS_URL}")
            try:
                answer = input("Have you read these terms and do you accept them? [y/N] ")
            except EOFError:                      # no one to answer (input redirected)
                answer = ""
            if answer.strip().lower() != "y":
                print("sample data not installed")
                return 3
            sample.install(args.source, args.dest, force=args.force, progress=print, accept_terms=True)
    except RuntimeError as e:                     # no public address yet
        print(e)
        return 2
    except (FileNotFoundError, ValueError, OSError) as e:
        print(f"sample data not installed: {e}")
        return 1
    return 0


# --------------------------------------------------------------- parser --
def _cmd_ref(args) -> int:
    """Reference data (SMAP L3, USCRN, ERA5-Land) of an AOI and period, cut to the box."""
    from pysgras import reference
    from pysgras.filters.spatial import AOI

    aoi = AOI.parse(args.aoi)
    opts: dict = {"progress": lambda msg: print(msg, flush=True)}
    if args.source == "smap":
        opts.update(product=args.smap_product, version=args.smap_version, passes=tuple(args.passes),
                    max_gb=args.max_gb, size_only=args.size_only, keep_raw=args.keep_raw,
                    force=args.force, threads=args.threads, settings=_settings(args))
    elif args.source == "uscrn":
        opts.update(states=args.states)
    else:
        opts.update(force=args.force, settings=_settings(args))
    t0 = time.time()
    try:
        counts = reference.fetch(args.source, aoi.bbox, args.start, args.end, args.out, **opts)
    except Exception as e:
        from pysgras.reference.smap import TooLarge

        if args.verbose and not isinstance(e, TooLarge):
            raise
        print(f"{args.source}: {type(e).__name__}: {e}")
        return 3 if isinstance(e, TooLarge) else 1
    print(f"{args.source}: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    print(f"output: {args.out}/{args.source}  ({time.time() - t0:.0f} s)")
    return 1 if counts.get("failed") else 0


# help texts shared by several commands
_H_FILE = "local file; without it, --date, --hour and --sat select a file on the server"
_H_VARMAP = "variable map name or YAML file (default: chosen by the processor version)"
_H_WORKERS = "parallel server sessions (default from config, 4)"
_H_START = "first day, YYYY-MM-DD"
_H_END = "last day (inclusive), YYYY-MM-DD"
_H_SATS = "satellites, e.g. 1 2 (default: both)"


def _granule_args(s, required: bool = False) -> None:
    s.add_argument("--request-kb", type=int, default=None,
                   help="SFTP read request size in KiB (default from config, 64)")
    s.add_argument("--date", required=required, default=None,
                   help="granule centre day, e.g. 2026-08-01")
    s.add_argument("--hour", type=int, default=6, choices=[0, 6, 12, 18],
                   help="granule centre hour, UTC (default 6)")
    s.add_argument("--sat", type=int, default=1, choices=[1, 2], help="satellite (default 1)")
    s.add_argument("--product", default="L1",
                   help="L1 (default), or l2-ssm l2-ft l2-si l2-fb l2-sws l3-ssm l3-ft l3-fb")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pysgras",
                                description="PySGRAS: Python Spaceborne GNSS-R Analysis Software")
    p.add_argument("--version", action="version", version=f"pysgras {__version__}")
    p.add_argument("-v", "--verbose", action="store_true", help="more detailed log messages")
    p.add_argument("--config", default=None, help="path to pysgras.toml")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="<command>")

    s = sub.add_parser("config", help="show effective settings (password masked)")
    s.set_defaults(func=_cmd_config)

    s = sub.add_parser("ls", help="list a remote SFTP directory")
    s.add_argument("path", nargs="?", default="",
                   help="remote folder, e.g. HydroGNSS-1 (default: the login folder)")
    s.set_defaults(func=_cmd_ls)

    s = sub.add_parser("probe", help="diagnose how the SFTP server resolves paths")
    s.add_argument("path", nargs="?", default="HydroGNSS-1/L1A_L1B",
                   help="remote folder to test (default HydroGNSS-1/L1A_L1B)")
    s.set_defaults(func=_cmd_probe)

    s = sub.add_parser("inventory", help="list granules and file sizes on the server")
    s.add_argument("--start", required=True, help=_H_START)
    s.add_argument("--end", required=True, help=_H_END)
    s.add_argument("--sat", type=int, nargs="+", default=[1, 2], help=_H_SATS)
    s.add_argument("--product", default="L1",
                   help="L1, or l2-ssm l2-ft l2-si l2-fb l2-sws l3-ssm l3-ft l3-fb")
    s.set_defaults(func=_cmd_inventory)

    s = sub.add_parser("get", help="download one file of one granule (no processing)")
    _granule_args(s, required=True)
    s.add_argument("--kind", default="l1_metadata",
                   help="l1_metadata | ddm | coherent | direct_l1 | direct_l5 | blackbody | "
                        "bb_nadir_l1_lhcp | bb_nadir_l1_rhcp | bb_nadir_l5_lhcp | bb_nadir_l5_rhcp | "
                        "bb_zenith_l1 | bb_zenith_l5 | l2_*")
    s.add_argument("--out", default="data/raw", help="folder of the local mirror (default data/raw)")
    s.set_defaults(func=_cmd_get)

    s = sub.add_parser("inspect", help="file structure (local, or remote without download)")
    s.add_argument("file", nargs="?", default=None, help=_H_FILE)
    s.add_argument("--tracks", type=int, default=1, help="number of track groups to expand (default 1)")
    s.add_argument("--kind", default="l1_metadata",
                   help="file of a remote granule (default l1_metadata; the kinds of pysgras get)")
    s.add_argument("--block-kb", type=int, default=128, help="remote block size in KiB (default 128)")
    _granule_args(s)
    s.set_defaults(func=_cmd_inspect)

    s = sub.add_parser("read", help="read one granule (local or remote) into the canonical table")
    s.add_argument("file", nargs="?", default=None, help=_H_FILE)
    s.add_argument("--aoi", default="global",
                   help="preset, 'lon0,lat0,lon1,lat1' or .geojson (default global)")
    s.add_argument("--varmap", default=None, help=_H_VARMAP)
    s.add_argument("--no-prefilter", action="store_true", help="disable root track prefilter")
    s.add_argument("--buffer-deg", type=float, default=None, help="prefilter buffer in deg (default 10)")
    s.add_argument("--block-kb", type=int, default=128, help="remote block size in KiB")
    s.add_argument("--head", type=int, default=5, help="rows to print (default 5)")
    s.add_argument("--out", default=None, help="optional .parquet output")
    s.add_argument("--no-index", action="store_true", help="remote: do not use or update the track index")
    s.add_argument("--coherent", action="store_true",
                   help="read the 25 Hz coherent-channel samples (L1B-CC) instead of the 1 Hz points")
    s.add_argument("--channels", type=int, nargs="+", default=None,
                   help="--coherent: front ends to read (0 L1 LHCP, 1 L1 RHCP, 2 L5 LHCP, 3 L5 RHCP)")
    s.add_argument("--no-mirror", action="store_true", help="--date: read the server even if mirrored")
    s.add_argument("--table", default=None, choices=["low", "high"], help="--product l2-si: 1 Hz or 25 Hz")
    s.add_argument("--per-channel", action="store_true", help="--product l2-sws: one row per channel")
    s.add_argument("--keep-empty", action="store_true",
                   help="L2/L3: keep rows without retrieval (dropped by default)")
    s.add_argument("--quality", default=None,
                   help="L2: print the rejections of a quality preset (default, strict, wind, sea_ice)")
    _granule_args(s)
    s.set_defaults(func=_cmd_read)

    s = sub.add_parser("index", help="track index: build for a period, --update to today, --status")
    s.add_argument("--start", default=None, help=_H_START)
    s.add_argument("--end", default=None, help=_H_END)
    s.add_argument("--update", action="store_true",
                   help="index from the newest indexed day (minus --recheck-days) to today")
    s.add_argument("--recheck-days", type=int, default=7,
                   help="--update: days before the newest indexed day that are checked again (default 7)")
    s.add_argument("--status", action="store_true", help="summary of the local index, no server access")
    s.add_argument("--sat", type=int, nargs="+", default=[1, 2], help=_H_SATS)
    s.add_argument("--workers", type=int, default=None, help=_H_WORKERS)
    s.add_argument("--index-dir", default=None, help="default from config (data/index)")
    s.add_argument("--block-kb", type=int, default=128, help="remote block size in KiB (default 128)")
    s.add_argument("--varmap", default=None, help=_H_VARMAP)
    s.add_argument("--force", action="store_true", help="rebuild complete indexes too")
    s.set_defaults(func=_cmd_index)

    s = sub.add_parser("passes", help="tracks crossing an AOI in a period, from the local index")
    s.add_argument("--aoi", required=True, help="preset, 'lon0,lat0,lon1,lat1' or .geojson")
    s.add_argument("--start", required=True, help=_H_START)
    s.add_argument("--end", required=True, help=_H_END)
    s.add_argument("--sat", type=int, default=None, choices=[1, 2], help="one satellite (default: both)")
    s.add_argument("--index-dir", default=None, help="default from config (data/index)")
    s.add_argument("--max-rows", type=int, default=60, help="rows to print (default 60)")
    s.add_argument("--out", default=None, help="optional CSV output")
    s.set_defaults(func=_cmd_passes)

    s = sub.add_parser("timecheck", help="UTC vs GPS time check of the time stamps")
    s.add_argument("file", nargs="?", default=None, help=_H_FILE)
    _granule_args(s)
    s.set_defaults(func=_cmd_timecheck)

    s = sub.add_parser("extract", help="L1 points, or an L2/L3 product (--product), to Parquet/NetCDF")
    s.add_argument("--start", required=True, help=_H_START)
    s.add_argument("--end", required=True, help=_H_END)
    s.add_argument("--aoi", required=True, help="preset (turkiye), 'lon0,lat0,lon1,lat1' or .geojson")
    s.add_argument("--out", required=True, help="output folder")
    s.add_argument("--sat", type=int, nargs="+", default=[1, 2], help=_H_SATS)
    s.add_argument("--mode", choices=["remote", "download", "local"], default="remote",
                   help="remote: in place (mirrored files read locally); download; local: mirror only")
    s.add_argument("--product", default="L1",
                   help="L1 (default), or l2-ssm l2-ft l2-si l2-fb l2-sws l3-ssm l3-ft l3-fb "
                        "(files are mirrored, then read locally)")
    s.add_argument("--table", choices=["points", "coherent", "low", "high"], default=None,
                   help="L1: points (1 Hz, default) or coherent (25 Hz); l2-si: low (1 Hz, default) or high")
    s.add_argument("--keep-empty", action="store_true",
                   help="L2/L3: keep rows without retrieval (default: dropped)")
    s.add_argument("--per-channel", action="store_true", help="l2-sws: one row per receiver channel")
    s.add_argument("--force", action="store_true", help="L2/L3: redo files already in the manifest")
    s.add_argument("--channels", type=int, nargs="+", default=None, help="--table coherent: front ends")
    s.add_argument("--no-mirror", action="store_true", help="remote mode: ignore local mirrored files")
    s.add_argument("--workers", type=int, default=None, help=_H_WORKERS)
    s.add_argument("--block-kb", type=int, default=128, help="remote block size in KiB (default 128)")
    s.add_argument("--buffer-deg", type=float, default=None, help="prefilter buffer in deg (default 10)")
    s.add_argument("--varmap", default=None, help=_H_VARMAP)
    s.add_argument("--keep-raw", action="store_true", help="download mode: keep raw files")
    s.add_argument("--request-kb", type=int, default=None, help="SFTP read request size in KiB")
    s.add_argument("--no-index", action="store_true",
                   help="do not use or update the track index (L2: do not skip granules outside the AOI)")
    s.set_defaults(func=_cmd_extract)

    s = sub.add_parser("join", help="add L2 product columns to L1 points (Parquet in, Parquet out)")
    s.add_argument("--l1", required=True, help="L1 points (Parquet file or extract output folder)")
    s.add_argument("--l2", required=True, nargs="+",
                   help="L2 tables, each 'path' or 'prefix=path' (e.g. ssm=data/products/l2_ssm)")
    s.add_argument("--out", required=True, help="output .parquet")
    s.add_argument("--tolerance", default=None, help="time tolerance, e.g. 0.5s (default: equal times)")
    s.add_argument("--signal", nargs="+", default=None, help="keep L1 rows of these signals (L1, L5)")
    s.add_argument("--pol", nargs="+", default=None, help="keep L1 rows of these polarizations")
    s.set_defaults(func=_cmd_join)

    s = sub.add_parser("mirror", help="copy granule files to the local mirror (data/raw), or --status")
    s.add_argument("--start", default=None, help=_H_START)
    s.add_argument("--end", default=None, help=_H_END)
    s.add_argument("--sat", type=int, nargs="+", default=[1, 2], help=_H_SATS)
    s.add_argument("--kinds", nargs="+", default=["l1"],
                   help="file kinds or groups: l1 (metadata), calibration, ddm, coherent, direct_l1, ..., "
                        "l2 (all L2), l2-ssm l2-ft l2-si l2-fb l2-sws, l3 (all L3), l3-ssm l3-ft l3-fb")
    s.add_argument("--mirror-dir", default=None, help="default from config (data/raw)")
    s.add_argument("--status", action="store_true", help="list the mirrored granules")
    s.add_argument("--progress", action="store_true", help="show download progress")
    s.set_defaults(func=_cmd_mirror)

    s = sub.add_parser("calib", help="L1a calibration files: direct-signal power and blackbody DDMs")
    s.add_argument("paths", nargs="+", help="granule folders (data/raw/<granule>) or files")
    s.add_argument("--out", default=None, help="folder for one Parquet table per file")
    s.add_argument("--all-vars", action="store_true", help="also keep the unmapped 1-D variables")
    s.set_defaults(func=_cmd_calib)

    s = sub.add_parser("benchmark", help="time local and remote reads (CSV + environment JSON)")
    s.add_argument("--out", default=None, help="CSV path (default benchmarks/results/bench_<time>.csv)")
    s.add_argument("--cases", nargs="+", default=None,
                   help="any of: local query remote download ddm (default all)")
    s.add_argument("--local", nargs="+", default=None,
                   help="local metadata_L1_merged.nc files (default data/raw/*/metadata_L1_merged.nc)")
    s.add_argument("--remote", nargs="+", default=None,
                   help="granule ids for the remote cases (default: those of the local files)")
    s.add_argument("--index-dir", default=None, help="default from config (data/index)")
    s.add_argument("--center", type=float, nargs=2, default=[75.0, 20.0], metavar=("LON", "LAT"),
                   help="centre of the AOI squares (default 75 20)")
    s.add_argument("--sizes", type=float, nargs="+", default=[2.0, 10.0, 20.0, 40.0],
                   help="AOI square sides in degrees (the global box is always added)")
    s.add_argument("--repeat", type=int, default=3, help="repeats of the local and query cases")
    s.add_argument("--repeat-remote", type=int, default=1, help="repeats of the remote cases")
    s.add_argument("--ddm-counts", type=int, nargs="+", default=[1, 5], help="DDMs per remote DDM run")
    s.add_argument("--request-kb", type=int, default=None, help="SFTP read request size in KiB")
    s.set_defaults(func=_cmd_benchmark)

    s = sub.add_parser("ref", help="reference data for an AOI and period: SMAP L3, USCRN, ERA5-Land rainfall")
    s.add_argument("source", choices=["smap", "uscrn", "era5land"], help="data source")
    s.add_argument("--aoi", required=True, help="preset, 'lon_min,lat_min,lon_max,lat_max' or GeoJSON "
                                                "(its bounding box is used); write --aoi=-103,33.5,... "
                                                "when the box starts with a negative number")
    s.add_argument("--start", required=True, help=_H_START)
    s.add_argument("--end", required=True, help=_H_END)
    s.add_argument("--out", default="data/reference", help="tables go to <out>/<source>/")
    s.add_argument("--force", action="store_true", help="fetch again what is already there")
    s.add_argument("--smap-product", default="SPL3SMP_E", choices=["SPL3SMP_E", "SPL3SMP"],
                   help="SMAP L3 enhanced 9 km (default) or 36 km")
    s.add_argument("--smap-version", default=None, help="product version, e.g. 006 (default: built in)")
    s.add_argument("--passes", nargs="+", default=["AM"], choices=["AM", "PM"],
                   help="SMAP overpasses: AM (6 a.m. descending, default) and/or PM")
    s.add_argument("--max-gb", type=float, default=None,
                   help="SMAP: stop with exit code 3 before the download when the files are larger")
    s.add_argument("--size-only", action="store_true", help="SMAP: report the download size and stop")
    s.add_argument("--keep-raw", action="store_true", help="SMAP: keep the global HDF5 files")
    s.add_argument("--threads", type=int, default=4, help="SMAP: parallel downloads")
    s.add_argument("--states", nargs="+", default=None,
                   help="USCRN: read only the station files of these states, e.g. OK KS TX")
    s.set_defaults(func=_cmd_ref)

    s = sub.add_parser("sample", help="install the sample data set of the examples (no account), or --info")
    s.add_argument("--from", dest="source", default=None, metavar="ZIP",
                   help="local zip or http(s) address (default: the published archive)")
    s.add_argument("--dest", default=None,
                   help="target folder (default: data/sample, or data/sample-real for HydroGNSS data)")
    s.add_argument("--force", action="store_true", help="install again over an existing sample")
    s.add_argument("--accept-esa-terms", action="store_true",
                   help="for an archive with HydroGNSS data: you have read and accept the ESA terms")
    s.add_argument("--info", action="store_true",
                   help="list the installed sample (--dest, or the one the notebooks find)")
    s.set_defaults(func=_cmd_sample)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
