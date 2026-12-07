"""Sample data set of the example notebooks: find it, install it from the zip, list it.

There are two archives with the same folders and file names, so the examples run on either:

- the **synthetic** archive holds invented values written by ``pysgras.testing`` (and a cut of real
  SMAP soil moisture). It is public: ``pysgras sample`` installs it, no account is needed.
- the **real** archive holds small extracts of HydroGNSS products. HydroGNSS data are owned by ESA
  and may be passed on only to users who accept the ESA terms (``TERMS_URL``), so this archive is
  installed only with ``accept_terms=True`` (``pysgras sample --from FILE.zip --accept-esa-terms``).

In Python:

    import pysgras
    SAMPLE = pysgras.sample.path()        # folder of the installed sample (the real one if both are there)
    print(pysgras.sample.notice())        # what kind of data it holds
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["DOI", "ENV", "KINDS", "REAL_DEST", "REAL_DOI", "SHA256", "TERMS_URL", "URL", "VERSION",
           "TermsNotAccepted", "candidates", "info", "install", "is_complete", "kind", "manifest", "mark",
           "notice", "pack", "path", "sha256"]

VERSION = "1"                     # version of the data set (not of the package)
"""Version of the sample data set (not of the package)."""
URL = "https://zenodo.org/records/24955540/files/pysgras-sample-v1.zip?download=1"   # synthetic archive
"""Download address of the synthetic archive, used by ``pysgras sample``."""
SHA256 = "7b41f9e700ddc9cabc03b72264a9c88059f7c7db684fa6d8a91464cca022a079"     # checksum of that zip
"""SHA-256 sum of the synthetic archive; a download with another sum is refused."""
DOI = "10.5281/zenodo.24955540"   # Zenodo record of the synthetic archive
"""DOI of the Zenodo record of the synthetic archive."""
REAL_DOI = "10.5281/zenodo.24956054"   # restricted Zenodo record of the archive with HydroGNSS extracts
"""DOI of the restricted Zenodo record of the archive with HydroGNSS extracts (access on request)."""
ENV = "PYSGRAS_SAMPLE"            # environment variable with the sample folder
"""Environment variable with the folder of the sample data."""
DEFAULT_DEST = Path("data") / "sample"              # synthetic archive
REAL_DEST = Path("data") / "sample-real"            # archive of HydroGNSS extracts
"""Default folder of the archive with HydroGNSS extracts."""
MANIFEST = "MANIFEST.json"
ZIP_NAME = f"pysgras-sample-v{VERSION}.zip"
REAL_ZIP_NAME = f"pysgras-sample-hydrognss-v{VERSION}.zip"
KINDS = ("synthetic", "real")
"""Kinds of sample archive: invented values or HydroGNSS extracts."""
TERMS_URL = ("https://earth.esa.int/eogateway/documents/20142/1564626/"
             "Terms-and-Conditions-for-the-use-of-ESA-Data.pdf")
"""Address of the ESA terms that apply to the archive with HydroGNSS extracts."""
ACCEPTED_FILE = "ESA_TERMS_ACCEPTED.txt"
_NOTICES = {
    "synthetic": "PySGRAS sample data: SYNTHETIC values written by pysgras.testing, not measurements "
                 "(the SMAP files are real data from NASA NSIDC DAAC).",
    "real": "PySGRAS sample data: extracts of HydroGNSS products, (c) ESA 2026. Data provided by the "
            f"European Space Agency (ESA) under its terms: {TERMS_URL}",
}


class TermsNotAccepted(PermissionError):
    """The archive holds HydroGNSS data and the ESA terms were not accepted."""

_HINT = ("install it with `pysgras sample` (or `pysgras sample --from FILE.zip`), "
         f"or set {ENV} to its folder")


def _is_sample(folder: Path) -> bool:
    return folder.is_dir() and ((folder / MANIFEST).is_file() or (folder / "points").is_dir())


def candidates(start: str | Path | None = None) -> list[Path]:
    """Folders searched by ``path``, in order: ``PYSGRAS_SAMPLE``, then ``data/sample-real`` and
    ``data/sample`` in the working folder and in each of its parents."""
    out = []
    if os.environ.get(ENV):
        out.append(Path(os.environ[ENV]))
    here = Path(start) if start else Path.cwd()
    for d in (here, *here.parents):
        out.extend([d / REAL_DEST, d / DEFAULT_DEST])
    return out


def kind(folder: str | Path | None = None) -> str:
    """``synthetic`` or ``real``: what the sample in ``folder`` (default: the installed one) holds.

    A sample without this entry in its manifest was made before the synthetic archive existed and
    holds HydroGNSS extracts, so it counts as ``real``.
    """
    folder = Path(folder) if folder else path()
    mf = folder / MANIFEST
    value = json.loads(mf.read_text(encoding="utf-8")).get("kind") if mf.is_file() else None
    return value if value in KINDS else "real"


def notice(folder: str | Path | None = None) -> str:
    """One sentence that says what the sample holds and under which conditions; print it with results."""
    return _NOTICES[kind(folder)]


def mark(fig, folder: str | Path | None = None, text: str = "synthetic sample data") -> bool:
    """Write ``text`` into the lower right corner of a matplotlib figure when the sample is synthetic.

    Does nothing for a sample of HydroGNSS extracts. Call it before a figure made from the sample is
    saved, so that the figure itself says what it shows. Returns True when the text was written.
    """
    if kind(folder) != "synthetic":
        return False
    fig.text(0.995, 0.005, text, ha="right", va="bottom", fontsize=7, color="#777777")
    return True


def path(start: str | Path | None = None, kind: str | None = None) -> Path:
    """Folder of the installed sample data set; ``FileNotFoundError`` with the way to get it.

    With both archives installed the real one is returned; ``kind="synthetic"`` or ``kind="real"``
    asks for one of them.
    """
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    for c in candidates(start):
        if _is_sample(c) and (kind is None or _kind_of(c) == kind):
            return c.resolve()
    wanted = f"{kind} " if kind else ""
    raise FileNotFoundError(f"PySGRAS {wanted}sample data not found: {_HINT}")


def sha256(file: str | Path, chunk: int = 1 << 20) -> str:
    """SHA-256 of a file as a hexadecimal string."""
    h = hashlib.sha256()
    with open(file, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def _files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.name != MANIFEST)


def manifest(folder: str | Path, kind: str = "synthetic") -> dict:
    """File list of a sample folder: its kind and the relative path, size and SHA-256 of every file."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    folder = Path(folder)
    files = [{"path": p.relative_to(folder).as_posix(), "bytes": p.stat().st_size, "sha256": sha256(p)}
             for p in _files(folder) if p.name != ACCEPTED_FILE]
    return {"name": "pysgras-sample", "version": VERSION, "kind": kind, "files": files}


def pack(folder: str | Path, out: str | Path, kind: str = "synthetic") -> dict:
    """Write the zip of a sample folder (with ``MANIFEST.json``) and ``<zip>.sha256`` beside it.

    ``kind`` says what the folder holds: ``synthetic`` (invented values) or ``real`` (HydroGNSS
    extracts; such an archive is installed only after the ESA terms are accepted). The manifest is
    also written into ``folder``. Returns the number of files, the sizes and the checksum.
    """
    folder, out = Path(folder), Path(out)
    man = manifest(folder, kind)
    text = json.dumps(man, indent=1) + "\n"
    (folder / MANIFEST).write_bytes(text.encode("utf-8"))        # bytes: the same file on every system
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(folder / MANIFEST, MANIFEST)
        for e in man["files"]:
            z.write(folder / e["path"], e["path"])
    digest = sha256(out)
    Path(str(out) + ".sha256").write_bytes(f"{digest}  {out.name}\n".encode())
    return {"files": len(man["files"]), "bytes": sum(e["bytes"] for e in man["files"]),
            "zip_bytes": out.stat().st_size, "sha256": digest}


def is_complete(folder: str | Path, check_hash: bool = False) -> bool:
    """True when every file of the manifest in ``folder`` is there with its size (and hash)."""
    folder = Path(folder)
    mf = folder / MANIFEST
    if not mf.is_file():
        return False
    for e in json.loads(mf.read_text(encoding="utf-8"))["files"]:
        p = folder / e["path"]
        if not p.is_file() or p.stat().st_size != e["bytes"]:
            return False
        if check_hash and sha256(p) != e["sha256"]:
            return False
    return True


def _download(url: str, target: Path, progress: Callable[[str], None] | None) -> None:
    with urllib.request.urlopen(url, timeout=60) as r, open(target, "wb") as f:  # noqa: S310
        total = int(r.headers.get("Content-Length") or 0)
        done, step = 0, 0
        while block := r.read(1 << 20):
            f.write(block)
            done += len(block)
            if progress and total and done * 10 // total > step:
                step = done * 10 // total
                progress(f"{done / 1e6:.0f} of {total / 1e6:.0f} MB")


def _kind_of(folder: Path) -> str:
    return kind(folder)


def _archive_kind(zip_path: Path) -> str:
    with zipfile.ZipFile(zip_path) as z:
        if MANIFEST not in z.namelist():
            raise ValueError(f"not a PySGRAS sample archive (no {MANIFEST})")
        value = json.loads(z.read(MANIFEST).decode("utf-8")).get("kind")
    return value if value in KINDS else "real"


def _check_terms(zip_path: Path, accept_terms: bool) -> str:
    found = _archive_kind(zip_path)
    if found == "real" and not accept_terms:
        raise TermsNotAccepted(
            "this archive holds HydroGNSS data, which are owned by ESA and may be passed on only to users "
            f"who accept the ESA terms ({TERMS_URL}). Read them; if you accept them, install with "
            "`pysgras sample --from FILE.zip --accept-esa-terms` (Python: accept_terms=True)")
    return found


def _extract(zip_path: Path, dest: Path) -> int:
    root = dest.resolve()
    with zipfile.ZipFile(zip_path) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        for m in members:       # refuse the whole archive before anything is written
            target = (root / m.filename).resolve()
            if target != root and root not in target.parents:
                raise ValueError(f"unsafe path in the archive: {m.filename}")
        if MANIFEST not in {m.filename for m in members}:
            raise ValueError(f"not a PySGRAS sample archive (no {MANIFEST})")
        for m in members:
            target = root / m.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    return len(members) - 1          # without the manifest


def install(source: str | Path | None = None, dest: str | Path | None = None, force: bool = False,
            checksum: str | None = None, progress: Callable[[str], None] | None = None,
            accept_terms: bool = False) -> Path:
    """Install a sample data set and return its folder.

    ``source``: a local zip or an http(s) address; None takes the published synthetic archive (``URL``).
    ``dest``: the target folder; by default ``data/sample`` for a synthetic archive and
    ``data/sample-real`` for one with HydroGNSS extracts. Nothing is done when ``dest`` already holds
    the complete set, unless ``force``. A downloaded file is checked against ``checksum`` (default: the
    published ``SHA256``). The archive is checked before extraction: entries that would leave ``dest``
    are refused, and after extraction every file is compared with the manifest.

    An archive with HydroGNSS extracts is installed only with ``accept_terms=True``, which states that
    you have read and accept the ESA terms (``TERMS_URL``); otherwise ``TermsNotAccepted`` is raised
    and nothing is written. The acceptance is noted in a text file in the installed folder.
    """
    if not source and not force and is_complete(Path(dest) if dest is not None else DEFAULT_DEST):
        there = Path(dest) if dest is not None else DEFAULT_DEST
        if progress:
            progress(f"sample data already in {there.as_posix()} (use --force to install again)")
        return there.resolve()
    src = str(source) if source else URL
    if not src:
        raise RuntimeError("the sample archive has no public address yet (it is set at the first public "
                           "release): give a local zip, `pysgras sample --from FILE.zip`")
    remote = src.startswith(("http://", "https://"))
    if remote:
        expected = checksum if checksum is not None else (SHA256 if src == URL else "")
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / ZIP_NAME
            if progress:
                progress(f"downloading {src}")
            _download(src, zip_path, progress)
            if expected and sha256(zip_path) != expected.lower():
                raise ValueError("checksum of the downloaded archive is wrong: nothing installed")
            dest, found, n = _unpack(zip_path, dest, force, accept_terms, progress)
    else:
        zip_path = Path(src)
        if not zip_path.is_file():
            raise FileNotFoundError(f"no such file: {zip_path}")
        if checksum and sha256(zip_path) != checksum.lower():
            raise ValueError("checksum of the archive is wrong: nothing installed")
        dest, found, n = _unpack(zip_path, dest, force, accept_terms, progress)
    if n < 0:
        return dest.resolve()
    if not is_complete(dest, check_hash=True):
        raise ValueError(f"the files in {dest.as_posix()} do not match the manifest of the archive")
    if found == "real":
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        text = (f"The ESA terms for the utilisation of ESA Earth observation data were accepted on {stamp}\n"
                f"when this sample of HydroGNSS data was installed.\n{TERMS_URL}\n")
        (dest / ACCEPTED_FILE).write_bytes(text.encode("utf-8"))
    if progress:
        progress(f"{n} files installed in {dest.as_posix()} ({found} sample)")
        progress(_NOTICES[found])
    return dest.resolve()


def _unpack(zip_path: Path, dest, force: bool, accept_terms: bool, progress) -> tuple[Path, str, int]:
    """Check the terms, choose the folder by the kind of the archive and extract; -1 files = already there."""
    found = _check_terms(zip_path, accept_terms)
    dest = Path(dest) if dest is not None else (REAL_DEST if found == "real" else DEFAULT_DEST)
    if not force and is_complete(dest):
        if progress:
            progress(f"sample data already in {dest.as_posix()} (use --force to install again)")
        return dest, found, -1
    return dest, found, _extract(zip_path, dest)


def info(folder: str | Path | None = None) -> dict:
    """Folder, version, size and content (per top-level folder) of an installed sample."""
    folder = Path(folder) if folder else path()
    if not _is_sample(folder):
        raise FileNotFoundError(f"no PySGRAS sample data in {folder}: {_HINT}")
    mf = folder / MANIFEST
    version = json.loads(mf.read_text(encoding="utf-8")).get("version") if mf.is_file() else None
    parts: dict[str, dict] = {}
    for p in _files(folder):
        if p.name == ACCEPTED_FILE:
            continue
        rel = p.relative_to(folder)
        key = rel.parts[0] if len(rel.parts) > 1 else "."
        d = parts.setdefault(key, {"files": 0, "bytes": 0})
        d["files"] += 1
        d["bytes"] += p.stat().st_size
    return {"path": str(folder.resolve()), "version": version, "kind": kind(folder),
            "complete": is_complete(folder) if mf.is_file() else None,
            "files": sum(d["files"] for d in parts.values()),
            "bytes": sum(d["bytes"] for d in parts.values()), "content": parts}
