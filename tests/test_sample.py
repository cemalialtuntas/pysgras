"""Sample data set: pack, install, find, list; refusal of unsafe or wrong archives."""

import json
import zipfile

import pytest

from pysgras import sample
from pysgras.cli import main


def _folder(root):
    src = root / "src_sample"
    (src / "points" / "sat_id=HG1").mkdir(parents=True)
    (src / "points" / "sat_id=HG1" / "a.parquet").write_bytes(b"abc" * 100)
    (src / "ddm").mkdir()
    (src / "ddm" / "d.npz").write_bytes(b"\x00" * 50)
    (src / "README.md").write_bytes(b"sample\n")            # bytes: no newline translation on Windows
    return src


def test_pack_install_info(tmp_path):
    src = _folder(tmp_path)
    z = tmp_path / "out" / sample.ZIP_NAME
    r = sample.pack(src, z)
    assert r["files"] == 3 and r["bytes"] == 300 + 50 + 7
    assert (tmp_path / "out" / (sample.ZIP_NAME + ".sha256")).read_text().startswith(r["sha256"])
    assert sample.is_complete(src)

    dest = tmp_path / "data" / "sample"
    msgs = []
    got = sample.install(z, dest, checksum=r["sha256"], progress=msgs.append)
    assert got == dest.resolve() and sample.is_complete(dest, check_hash=True)
    assert (dest / "points" / "sat_id=HG1" / "a.parquet").read_bytes() == b"abc" * 100
    assert "installed" in msgs[-2] and "SYNTHETIC" in msgs[-1]

    (dest / "README.md").write_bytes(b"simple\n")            # same size: kept, no reinstall
    sample.install(z, dest, progress=msgs.append)
    assert "already" in msgs[-1] and (dest / "README.md").read_bytes() == b"simple\n"
    sample.install(z, dest, force=True)
    assert (dest / "README.md").read_bytes() == b"sample\n"

    i = sample.info(dest)
    assert i["version"] == sample.VERSION and i["complete"] and i["files"] == 3
    assert i["content"]["points"] == {"files": 1, "bytes": 300} and i["content"]["."]["files"] == 1


def test_path(tmp_path, monkeypatch):
    monkeypatch.delenv(sample.ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError, match="pysgras sample"):
        sample.path()
    src = _folder(tmp_path)
    work = tmp_path / "project" / "examples"
    work.mkdir(parents=True)
    dest = tmp_path / "project" / "data" / "sample"
    sample.install(_zip(src, tmp_path), dest)
    monkeypatch.chdir(work)                                   # found from a sub-folder of the project
    assert sample.path() == dest.resolve()
    monkeypatch.setenv(sample.ENV, str(src))                  # the environment variable comes first
    assert sample.path() == src.resolve()


def _zip(src, root):
    z = root / "s.zip"
    sample.pack(src, z)
    return z


def test_refusals(tmp_path, monkeypatch):
    src = _folder(tmp_path)
    z = _zip(src, tmp_path)
    with pytest.raises(ValueError, match="checksum"):
        sample.install(z, tmp_path / "d1", checksum="0" * 64)
    assert not (tmp_path / "d1").exists()

    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr(sample.MANIFEST, '{"version": "1", "kind": "synthetic", "files": []}')
        zf.writestr("../outside.txt", "x")
    with pytest.raises(ValueError, match="unsafe"):
        sample.install(bad, tmp_path / "d2")
    assert not (tmp_path / "outside.txt").exists() and not (tmp_path / "d2").exists()

    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as zf:
        zf.writestr("a.txt", "x")
    with pytest.raises(ValueError, match="not a PySGRAS sample"):
        sample.install(other, tmp_path / "d3")

    with monkeypatch.context() as m:                            # a development copy without the address
        m.setattr(sample, "URL", "")
        with pytest.raises(RuntimeError, match="--from"):
            sample.install(None, tmp_path / "d4")
    with pytest.raises(FileNotFoundError):
        sample.install(tmp_path / "missing.zip", tmp_path / "d5")


def test_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(sample.ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    z = _zip(_folder(tmp_path), tmp_path)
    assert main(["sample", "--from", str(z)]) == 0             # default destination: data/sample here
    assert sample.path() == (tmp_path / "data" / "sample").resolve()
    assert main(["sample", "--info"]) == 0
    out = capsys.readouterr().out
    assert "points" in out and "version 1" in out
    if not sample.URL:
        assert main(["sample", "--dest", str(tmp_path / "x")]) == 2


def test_kinds_and_notice(tmp_path, monkeypatch):
    monkeypatch.delenv(sample.ENV, raising=False)
    src = _folder(tmp_path)
    syn = tmp_path / "syn.zip"
    sample.pack(src, syn)                                      # synthetic is the default
    real = tmp_path / "real.zip"
    sample.pack(src, real, kind="real")
    with pytest.raises(ValueError, match="kind"):
        sample.pack(src, tmp_path / "x.zip", kind="other")

    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    a = sample.install(syn)
    assert a == (project / "data" / "sample").resolve() and sample.kind(a) == "synthetic"
    assert "SYNTHETIC" in sample.notice(a) and sample.info(a)["kind"] == "synthetic"
    assert sample.path() == a

    with pytest.raises(sample.TermsNotAccepted, match="accept"):
        sample.install(real)
    assert not (project / "data" / "sample-real").exists()     # nothing written without the acceptance
    msgs = []
    b = sample.install(real, accept_terms=True, progress=msgs.append)
    assert b == (project / "data" / "sample-real").resolve() and sample.kind(b) == "real"
    note = (b / sample.ACCEPTED_FILE).read_text(encoding="utf-8")
    assert "accepted on" in note and sample.TERMS_URL in note
    assert "ESA" in sample.notice(b) and "ESA" in msgs[-1] and sample.is_complete(b, check_hash=True)
    assert sample.info(b)["files"] == 3                        # the note of the acceptance is not counted

    class Figure:                                              # stands for a matplotlib figure
        texts: list = []

        def text(self, x, y, s, **kwargs):
            self.texts.append(s)

    assert sample.mark(Figure(), a) and Figure.texts == ["synthetic sample data"]
    assert not sample.mark(Figure(), b) and len(Figure.texts) == 1     # nothing on a figure of real data
    assert sample.path() == b                                  # both installed: the real one
    assert sample.path(kind="synthetic") == a and sample.path(kind="real") == b
    with pytest.raises(ValueError):
        sample.path(kind="other")
    sample.install(None)                                       # already installed: no address needed


def test_archive_without_a_kind_counts_as_real(tmp_path):
    src = _folder(tmp_path)
    old = tmp_path / "old.zip"
    with zipfile.ZipFile(old, "w") as zf:                      # as packed before the kinds existed
        files = [{"path": "README.md", "bytes": 7, "sha256": sample.sha256(src / "README.md")}]
        zf.writestr(sample.MANIFEST, json.dumps({"name": "pysgras-sample", "version": "1", "files": files}))
        zf.write(src / "README.md", "README.md")
    with pytest.raises(sample.TermsNotAccepted):
        sample.install(old, tmp_path / "d")
    d = sample.install(old, tmp_path / "d", accept_terms=True)
    assert sample.kind(d) == "real"
    with pytest.raises(FileNotFoundError):
        sample.path(tmp_path / "nowhere", kind="synthetic")


def test_cli_asks_for_the_terms(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(sample.ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    real = tmp_path / "real.zip"
    sample.pack(_folder(tmp_path), real, kind="real")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert main(["sample", "--from", str(real)]) == 3          # no terminal, no flag: refused
    assert "--accept-esa-terms" in capsys.readouterr().out and not (tmp_path / "data").exists()

    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert main(["sample", "--from", str(real)]) == 3 and not (tmp_path / "data").exists()

    def no_answer(prompt=""):                                  # input redirected from an empty device
        raise EOFError

    monkeypatch.setattr("builtins.input", no_answer)
    assert main(["sample", "--from", str(real)]) == 3 and not (tmp_path / "data").exists()
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    assert main(["sample", "--from", str(real), "--dest", str(tmp_path / "asked")]) == 0
    assert sample.kind(tmp_path / "asked") == "real"

    assert main(["sample", "--from", str(real), "--accept-esa-terms"]) == 0
    assert (tmp_path / "data" / "sample-real" / sample.ACCEPTED_FILE).is_file()
    assert main(["sample", "--info"]) == 0
    out = capsys.readouterr().out
    assert "real sample" in out and "ESA" in out


def test_published_address():
    assert sample.URL.startswith("https://zenodo.org/records/")
    assert sample.URL.split("?")[0].endswith(sample.ZIP_NAME)
    assert len(sample.SHA256) == 64 and all(c in "0123456789abcdef" for c in sample.SHA256)
