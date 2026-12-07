"""Build the PDF User Manual from the MkDocs pages.

Usage: python tools/build_manual.py [--out FILE.pdf] [--tex] [--md]

The pages of docs/ are the only source: the web manual is built from them by MkDocs, and this tool joins them
in the order of the nav of mkdocs.yml, turns the MkDocs-only syntax into plain Markdown and calls Pandoc with
XeLaTeX. The API pages (`::: module` blocks of mkdocstrings) are written from the docstrings with griffe, the
library that mkdocstrings uses, so both versions show the same text.

Needs pandoc (2.9 or later) and a TeX distribution with xelatex (TeX Live or MiKTeX), and the docs extra
(`pip install -e ".[docs]"`). --tex also writes the LaTeX source next to the PDF, --md the joined Markdown.
Default output: site/pdf/pysgras-user-manual-<version>.pdf (site/ is git-ignored).
Fonts: Times New Roman, Arial and Courier New on Windows, the metric-equal Liberation fonts elsewhere.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SRC = ROOT / "src"
WIDTH = 88

# ---------------------------------------------------------------------------------------------- nav


def section_nav(nav) -> list:
    out = []
    for item in nav:
        if isinstance(item, str):
            out.append(("page", item, 1))
            continue
        (title, value), = item.items()
        if isinstance(value, str):
            out.append(("page", value, 1))
            continue
        out.append(("part", title))
        for sub in value:
            _walk(sub, 1, out)
    return out


def _walk(item, depth: int, out: list) -> None:
    if isinstance(item, str):
        out.append(("page", item, depth))
        return
    (title, value), = item.items()
    if isinstance(value, str):
        out.append(("page", value, depth))
        return
    if isinstance(value[0], str):                    # section with an index page: it opens the chapter
        out.append(("page", value[0], depth))
        rest = value[1:]
    else:
        out.append(("heading", title, depth))
        rest = value
    for sub in rest:
        _walk(sub, depth + 1, out)


# ----------------------------------------------------------------------------------------- griffe


class Api:
    def __init__(self) -> None:
        import griffe

        self.griffe = griffe
        self.pkg = griffe.load("pysgras", search_paths=[str(SRC)], resolve_aliases=True)

    def get(self, ident: str):
        parts = ident.split(".")
        return self.pkg if len(parts) == 1 else self.pkg[".".join(parts[1:])]

    @staticmethod
    def target(obj):
        return obj.final_target if obj.is_alias else obj

    @staticmethod
    def doc(obj) -> str:
        return textwrap.dedent(obj.docstring.value).strip() if obj.docstring else ""

    @staticmethod
    def params(fn, skip_self: bool) -> str:
        parts, star = [], False
        for p in fn.parameters:
            if skip_self and p.name in ("self", "cls") and not parts:
                continue
            kind = str(p.kind.value)
            if kind == "keyword-only" and not star:
                parts.append("*")
                star = True
            name = {"variadic positional": f"*{p.name}", "variadic keyword": f"**{p.name}"}.get(kind, p.name)
            if kind == "variadic positional":
                star = True
            s = name + (f": {p.annotation}" if p.annotation else "")
            if p.default is not None:
                s += (" = " if p.annotation else "=") + str(p.default)
            parts.append(s)
        return parts

    def signature(self, name: str, fn, skip_self: bool = False, returns: bool = True) -> str:
        parts = self.params(fn, skip_self)
        ret = f" -> {fn.returns}" if returns and getattr(fn, "returns", None) else ""
        one = f"{name}({', '.join(parts)}){ret}"
        if len(one) <= WIDTH:
            return one
        return f"{name}(\n" + "".join(f"    {p},\n" for p in parts) + f"){ret}"

    def members(self, mod, only: list[str] | None):
        names = only if only is not None else [str(n) for n in (mod.exports or [])]
        if not names:
            names = [n for n in mod.members if not n.startswith("_")]
        for n in names:
            m = mod.members.get(n)
            if m is None:
                continue
            t = self.target(m)
            if t.kind.value == "module":
                continue
            yield n, t

    def render(self, ident: str, level: int, options: dict) -> str:
        obj = self.target(self.get(ident))
        root = options.get("show_root_heading", True)
        out = []
        if obj.kind.value == "module":
            if root:
                out += [f"{'#' * level} `{ident}`", ""]
            if self.doc(obj):
                out += [self.doc(obj), ""]
            mlevel = level + 1 if root else level
            for name, m in self.members(obj, options.get("members")):
                out += self.member(name, m, mlevel)
        else:
            out += self.member(ident.split(".")[-1], obj, level)
        return "\n".join(out)

    def member(self, name: str, m, level: int) -> list[str]:
        h = "#" * level
        kind = m.kind.value
        out = []
        if kind == "function":
            out += [f"{h} `{name}()`", "", "```python", self.signature(name, m), "```", ""]
            if self.doc(m):
                out += [self.doc(m), ""]
        elif kind == "class":
            init = m.members.get("__init__")
            sig = self.signature(name, init if init is not None else m, skip_self=True, returns=False) \
                if (init is not None or getattr(m, "parameters", None)) else f"{name}()"
            out += [f"{h} `class {name}`", "", "```python", "class " + sig, "```", ""]
            if self.doc(m):
                out += [self.doc(m), ""]
            attrs = [(n, a) for n, a in m.members.items()
                     if not n.startswith("_") and a.kind.value == "attribute"
                     and (a.docstring or a.annotation)]
            if attrs:
                out += ["Attributes:", ""]
                for n, a in attrs:
                    ann = f": {a.annotation}" if a.annotation else ""
                    val = f" = {a.value}" if a.value is not None and len(str(a.value)) <= 40 else ""
                    d = f" {self.doc(a)}" if a.docstring else ""
                    out.append(f"- `{n}{ann}{val}`{d}")
                out.append("")
            for n, f in m.members.items():
                if n.startswith("_") or f.kind.value != "function":
                    continue
                f = self.target(f)
                sig = self.signature(n, f, skip_self=True)
                out += [f"{h}# `{name}.{n}()`", "", "```python", sig, "```", ""]
                if self.doc(f):
                    out += [self.doc(f), ""]
        else:
            val = str(m.value) if m.value is not None else ""
            out += [f"{h} `{name}`", ""]
            if val and len(val) <= 70:
                out += ["```python", f"{name} = {val}", "```", ""]
            elif m.annotation:
                out += ["```python", f"{name}: {m.annotation}", "```", ""]
            if self.doc(m):
                out += [self.doc(m), ""]
        return out


# --------------------------------------------------------------------------------------- markdown

LINK_MD = re.compile(r"\[([^\]]+)\]\((?!https?:)([^)#]*\.md)?(#[^)]*)?\)")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
SNIPPET = re.compile(r'^--8<--\s+"([^"]+)"\s*$')


def convert(text: str, page: Path, depth: int, api: Api | None) -> str:
    text = LINK_MD.sub(lambda mm: mm.group(1), text)   # links to other pages: plain text, also over two lines
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    fence = False
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("```"):
            fence = not fence
            out.append(line)
            i += 1
            continue
        if fence:
            out.append(line)
            i += 1
            continue
        m = SNIPPET.match(line)
        if m:
            spec = m.group(1).split(":")
            src = (ROOT / spec[0]).read_text(encoding="utf-8").splitlines()
            start = int(spec[1]) - 1 if len(spec) > 1 and spec[1] else 0
            end = int(spec[2]) if len(spec) > 2 and spec[2] else len(src)
            lines[i + 1:i + 1] = src[start:end]
            i += 1
            continue
        if line.startswith("::: "):
            ident = line[4:].strip()
            block = []
            i += 1
            while i < len(lines) and lines[i].startswith("    "):
                block.append(lines[i])
                i += 1
            opts = yaml.safe_load(textwrap.dedent("\n".join(block))) or {}
            opts = opts.get("options", {}) or {}
            if api is None:
                raise SystemExit("griffe is needed for the API pages: pip install -e .[docs]")
            out += ["", api.render(ident, opts.get("heading_level", 2) + depth - 1, opts), ""]
            continue
        if line.startswith(("!!! ", "??? ")):
            m2 = re.match(r'[!?]{3}\+?\s+(\w+)(?:\s+"([^"]*)")?', line)
            kind_word = m2.group(1).capitalize() if m2 else ""
            title = m2.group(2) if m2 and m2.group(2) is not None else kind_word
            body, i = _indented(lines, i + 1)
            out += [f"> **{title}**", ">"] + [f"> {b}" if b else ">" for b in body] + [""]
            continue
        m3 = re.match(r'^===\s+"([^"]+)"', line)
        if m3:
            body, i = _indented(lines, i + 1)
            out += [f"**{m3.group(1)}**", ""] + body + [""]
            continue
        hm = re.match(r"^(#{1,6})\s", line)
        if hm:
            level = len(hm.group(1)) + depth - 1
            line = "#" * min(level, 6) + line[len(hm.group(1)):]
        line = IMAGE.sub(lambda mm: _image(mm, page), line)
        out.append(line)
        i += 1
    return "\n".join(out)


def _indented(lines: list[str], i: int) -> tuple[list[str], int]:
    body = []
    while i < len(lines) and (lines[i].startswith("    ") or not lines[i].strip()):
        body.append(lines[i][4:])
        i += 1
    while body and not body[-1]:
        body.pop()
    return body, i


def _image(m, page: Path) -> str:
    alt, ref = m.group(1), m.group(2)
    path = (page.parent / ref).resolve()
    for cand in (path.with_suffix(".pdf"), path.with_suffix(".png"), path):
        if cand.exists() and cand.suffix in (".pdf", ".png", ".jpg"):
            return f"![{alt}]({cand.as_posix()})"
    print(f"warning: no PDF or PNG version of {ref} (page {page.name}); image left out", file=sys.stderr)
    return f"*[figure: {alt}]*"


BREAK_AFTER = ("/", "\\_", ".", "=", ",", "@", "+")


def breakable_code(source: str) -> str:
    """Allow line breaks inside inline code after / _ . = , @ +, so that long paths, URLs and names do not run
    into the margin (LaTeX never breaks inside a word of a monospaced font by itself)."""
    out, i, key = [], 0, "\\texttt{"
    while True:
        j = source.find(key, i)
        if j < 0:
            out.append(source[i:])
            return "".join(out)
        out.append(source[i:j + len(key)])
        k, depth = j + len(key), 1
        while depth:                                   # find the closing brace (escaped braces are \{ \})
            c = source[k]
            if c == "\\":
                k += 2
                continue
            depth += {"{": 1, "}": -1}.get(c, 0)
            k += 1
        body = source[j + len(key):k - 1]
        for mark in BREAK_AFTER:                       # not after a backslash: \\/ is part of Pandoc's --
            body = re.sub(r"(?<!\\)" + re.escape(mark), lambda m: m.group(0) + "\\allowbreak{}", body)
        body = re.sub(r"(?<=[a-z])(?=[A-Z])", r"\\allowbreak{}", body)     # inside CamelCase names
        out.append(body + "}")
        i = k


# ------------------------------------------------------------------------------------------- latex


def tex_escape(s: str) -> str:
    rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
           "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(rep.get(c, c) for c in s)


def cover_tex(cover: dict, version: str, date: str) -> str:
    e = tex_escape
    logo = DOCS / cover["logo"] if cover.get("logo") else None
    aff = r" \\ ".join(e(a) for a in cover.get("affiliation", []))
    logo_tex = r"\includegraphics[width=38mm]{" + logo.as_posix() + "}" if logo and logo.exists() else ""
    return rf"""
\begin{{titlepage}}
\centering
\vspace*{{25mm}}
{logo_tex}

\vspace{{14mm}}
{{\sffamily\bfseries\fontsize{{26}}{{31}}\selectfont {e(cover['title'])}\par}}
\vspace{{5mm}}
{{\sffamily\large {e(cover['subtitle'])}\par}}
\vspace{{10mm}}
{{\sffamily Version {e(version)} \quad {e(date)}\par}}
\vfill
{{\large\sffamily\bfseries {e(cover['author'])}\par}}
\vspace{{2mm}}
{{\sffamily ORCID {e(cover['orcid'])}\par}}
\vspace{{3mm}}
{{\sffamily {aff}\par}}
\vspace{{3mm}}
{{\sffamily \href{{mailto:{cover['email']}}}{{{e(cover['email'])}}}\par}}
\vspace{{10mm}}
{{\small\sffamily \url{{{cover['repository']}}} \\ {e(cover.get('license', ''))}\par}}
\vspace*{{12mm}}
\end{{titlepage}}
"""


HEADER = r"""
\usepackage{graphicx}
\usepackage{fvextra}
\fvset{breaklines=true,breakanywhere=true,fontsize=\footnotesize}
\usepackage{titlesec}
\titleformat{\part}[display]{\sffamily\bfseries\centering}{\Large\partname~\thepart}{6mm}{\Huge}
\titleformat{\chapter}[hang]{\sffamily\bfseries\LARGE}{\thechapter\hspace{6mm}}{0pt}{}
\titlespacing*{\chapter}{0pt}{-8mm}{8mm}
\titleformat*{\section}{\sffamily\bfseries\Large}
\titleformat*{\subsection}{\sffamily\bfseries\large}
\titleformat*{\subsubsection}{\sffamily\bfseries\normalsize}
\titleformat{\paragraph}[runin]{\sffamily\bfseries\normalsize}{}{0pt}{}[.]
\usepackage{fancyhdr}
\pagestyle{fancy}
\fancyhf{}
\fancyhead[L]{\sffamily\small PySGRAS User Manual}
\fancyhead[R]{\sffamily\small\nouppercase{\leftmark}}
\fancyfoot[C]{\sffamily\small\thepage}
\renewcommand{\headrulewidth}{0.3pt}
\fancypagestyle{plain}{\fancyhf{}\fancyfoot[C]{\sffamily\small\thepage}\renewcommand{\headrulewidth}{0pt}}
\setlength{\emergencystretch}{3em}
\usepackage{etoolbox}
\AtBeginEnvironment{longtable}{\small}
\setcounter{secnumdepth}{2}
\makeatletter
\renewcommand*\l@section{\@dottedtocline{1}{1.5em}{3.0em}}
\makeatother
"""


def fonts() -> dict:
    if sys.platform.startswith("win"):
        return {"mainfont": "Times New Roman", "sansfont": "Arial", "monofont": "Courier New"}
    return {"mainfont": "Liberation Serif", "sansfont": "Liberation Sans", "monofont": "Liberation Mono"}


# -------------------------------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=None, help="PDF file (default: site/pdf/...)")
    ap.add_argument("--tex", action="store_true", help="also write the LaTeX source next to the PDF")
    ap.add_argument("--md", action="store_true", help="also write the joined Markdown next to the PDF")
    args = ap.parse_args()

    for tool in ("pandoc", "xelatex"):
        if shutil.which(tool) is None:
            print(f"{tool} not found: install pandoc and a TeX distribution (TeX Live or MiKTeX)")
            return 2

    sys.path.insert(0, str(SRC))
    from pysgras import __version__

    cfg = yaml.safe_load((ROOT / "mkdocs.yml").read_text(encoding="utf-8"))
    cover = yaml.safe_load((DOCS / "manual" / "cover.yaml").read_text(encoding="utf-8"))
    try:
        api = Api()
    except ImportError:
        api = None

    parts = []
    for entry in section_nav(cfg["nav"]):
        if entry[0] == "part":
            parts.append(f"\n```{{=latex}}\n\\part{{{tex_escape(entry[1])}}}\n```\n")
        elif entry[0] == "heading":
            parts.append(f"\n{'#' * entry[2]} {entry[1]}\n")
        else:
            page = DOCS / entry[1]
            parts.append(convert(page.read_text(encoding="utf-8"), page, entry[2], api))
    text = "\n\n".join(parts) + "\n"

    out = args.out or ROOT / "site" / "pdf" / f"pysgras-user-manual-{__version__}.pdf"
    out = out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    date = dt.date.today().strftime("%d %B %Y").lstrip("0")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "manual.md").write_bytes(text.encode("utf-8"))
        (tmp / "header.tex").write_bytes(HEADER.encode("utf-8"))
        (tmp / "cover.tex").write_bytes(cover_tex(cover, __version__, date).encode("utf-8"))
        base = ["pandoc", str(tmp / "manual.md"), "-f", "markdown", "--standalone",
                "--top-level-division=chapter", "--toc", "--toc-depth=2",
                "--columns=50",                    # wider tables take the column widths of their dashes
                "--include-in-header", str(tmp / "header.tex"),
                "--include-before-body", str(tmp / "cover.tex"),
                "-V", "documentclass=report", "-V", "classoption=oneside", "-V", "papersize=a4",
                "-V", "geometry:margin=25mm", "-V", "fontsize=11pt", "-V", "colorlinks=true",
                "-V", "linkcolor=black", "-V", "urlcolor=blue", "-V", "toccolor=black",
                "-V", f"title-meta={cover['title']}", "-V", f"author-meta={cover['author']}"]
        for k, v in fonts().items():
            base += ["-V", f"{k}={v}"]
        base += ["-V", "monofontoptions=Scale=0.9"]          # Courier New is wide next to the text fonts
        if args.md:
            (out.with_suffix(".md")).write_bytes(text.encode("utf-8"))
        # Pandoc writes the LaTeX source and XeLaTeX runs here, so that plain code blocks can use the Verbatim
        # environment of fancyvrb (line breaks, small font) without redefining environments of LaTeX itself.
        tex = tmp / "manual.tex"
        subprocess.run(base + ["-o", str(tex)], check=True)
        source = tex.read_text(encoding="utf-8")
        source = breakable_code(source)
        for word in ("begin", "end"):
            source = source.replace(f"\\{word}{{verbatim}}", f"\\{word}{{Verbatim}}")
        tex.write_bytes(source.encode("utf-8"))
        if args.tex:
            out.with_suffix(".tex").write_bytes(source.encode("utf-8"))
        for run in range(3):                                   # table of contents and page references settle
            r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "manual.tex"],
                               cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if r.returncode:
                lines = r.stdout.decode("utf-8", "replace").splitlines()
                err = [i for i, x in enumerate(lines) if x.startswith("!")]
                print("\n".join(lines[err[0]:err[0] + 8] if err else lines[-25:]))
                print(f"xelatex failed in run {run + 1}; --tex writes the LaTeX source next to the PDF")
                return r.returncode
        shutil.copyfile(tmp / "manual.pdf", out)
    print(f"written {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
