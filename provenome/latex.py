"""LaTeX tables: every table in one version's source, printed and commented out, as plain data.

`parse_source(root, version)` finds the main file, flattens `\\input`, `\\include` and `\\subfile`
into one document, and returns (tables, abstract, repo_urls, hf_urls).

Printed tables come from the document with comments removed. Drafts are tables the authors never
printed: table environments inside runs of commented-out lines, inside `\\iffalse ... \\fi` or a
`comment` environment, after `\\end{document}`, or in a file whose `\\input` line is commented out.
They are returned with `commented=True` and no display number.

Downloaded sources are data: nothing here runs or compiles them. Every step tolerates odd input;
problems are written to `ParsedTable.notes` (or the document notes in `parse_source_full`), never
raised.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

from .models import Cell, ParsedTable

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------------------------
# Environments

FLOAT_ENVS = {"table", "table*", "wraptable", "wraptable*", "sidewaystable", "sidewaystable*",
              "longtable", "longtable*", "xltabular", "SCtable", "SCtable*", "sidewaystable*"}
SELF_TABULAR = {"longtable", "longtable*", "xltabular"}          # the float is itself the tabular
TABULAR_ENVS = {"tabular", "tabular*", "tabularx", "tabulary", "NiceTabular", "NiceTabular*",
                "tabu", "tblr", "longtable", "longtable*", "xltabular"}
WIDTH_FIRST = {"tabular*", "tabularx", "tabulary", "NiceTabular*", "xltabular"}  # {width}{spec}
GROUP_ENVS = {"minipage", "subtable", "subfigure", "subtable*"}
SUB_GROUP_ENVS = {"subtable", "subfigure", "subtable*"}         # captions inside are sub-captions

_BEGIN_END = re.compile(r"\\(begin|end)\s*\{([^{}\s]+)\}")
_INPUT = re.compile(
    r"\\(input|include|subfile|subfileinclude)\s*\{([^{}]*)\}"
    r"|\\input\s+([^\s{}\\%]+)"
    r"|\\(import|subimport|inputfrom|subinputfrom|includefrom|subincludefrom)\*?\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_NAME_HINT = ("main", "paper", "ms", "manuscript", "article", "arxiv")
_NAME_PENALTY = ("supp", "appendix", "response", "rebuttal", "cover", "letter", "poster", "slides")


# ---------------------------------------------------------------------------------------------
# Results

@dataclass
class ParsedSource:
    """Everything parse_source finds, plus the notes a debugging report wants."""
    tables: list[ParsedTable] = field(default_factory=list)
    abstract: str = ""
    repo_urls: list[str] = field(default_factory=list)
    hf_urls: list[str] = field(default_factory=list)
    main_file: str | None = None
    files: list[str] = field(default_factory=list)      # every file flattened into the document
    notes: list[str] = field(default_factory=list)      # document-level notes (missing files, ...)


def parse_source(root: Path, version: str) -> tuple[list[ParsedTable], str, list[str], list[str]]:
    """(tables, abstract, repo_urls, hf_urls) for one version's unpacked LaTeX source."""
    res = parse_source_full(root, version)
    return res.tables, res.abstract, res.repo_urls, res.hf_urls


def parse_source_full(root: Path, version: str) -> ParsedSource:
    out = ParsedSource()
    try:
        _parse(Path(root), version, out)
    except Exception as e:  # never raise on odd input
        log.exception("LaTeX parse failed for %s %s", root, version)
        out.notes.append(f"parse failed: {type(e).__name__}: {e}")
    return out


# ---------------------------------------------------------------------------------------------
# Small scanning helpers

def _comment_start(line: str) -> int:
    """Index of the first unescaped % in a line, or -1."""
    i = line.find("%")
    while i != -1:
        k, n = i - 1, 0
        while k >= 0 and line[k] == "\\":
            n += 1
            k -= 1
        if n % 2 == 0:
            return i
        i = line.find("%", i + 1)
    return -1


def _strip_comments(text: str) -> str:
    """Remove unescaped % comments from every line, keeping line breaks."""
    out = []
    for line in text.split("\n"):
        c = _comment_start(line)
        out.append(line if c < 0 else line[:c])
    return "\n".join(out)


def _skip_ws(s: str, i: int) -> int:
    n = len(s)
    while i < n and s[i] in " \t\r\n":
        i += 1
    return i


def _read_brace(s: str, i: int) -> tuple[str, int] | None:
    """Read a {...} group starting at s[i] (after whitespace). Returns (content, index after)."""
    i = _skip_ws(s, i)
    if i >= len(s) or s[i] != "{":
        return None
    depth, j, n = 0, i, len(s)
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    return None


def _read_bracket(s: str, i: int, open_: str = "[", close: str = "]") -> tuple[str, int] | None:
    """Read an optional [...] (or (...)) group, ignoring brackets inside braces."""
    i = _skip_ws(s, i)
    if i >= len(s) or s[i] != open_:
        return None
    depth, j, n = 0, i + 1, len(s)
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == close and depth <= 0:
            return s[i + 1:j], j + 1
        j += 1
    return None


def _read_arg(s: str, i: int) -> tuple[str, int] | None:
    """A mandatory argument: a brace group, a control sequence or a single character."""
    i = _skip_ws(s, i)
    if i >= len(s):
        return None
    if s[i] == "{":
        return _read_brace(s, i)
    if s[i] == "\\":
        m = re.match(r"\\([A-Za-z@]+|.)", s[i:])
        if m:
            return m.group(0), i + m.end()
    if s[i] in "}]&":
        return None
    return s[i], i + 1


def _skip_opts(s: str, i: int) -> int:
    while True:
        r = _read_bracket(s, i)
        if r is None:
            return i
        i = r[1]


def _blank(s: str) -> str:
    """Same length, line breaks kept, everything else a space: keeps offsets aligned."""
    return re.sub(r"[^\n]", " ", s)


# ---------------------------------------------------------------------------------------------
# Environments with nesting

@dataclass
class _Env:
    name: str
    start: int           # offset of \begin
    inner: int           # offset just after \begin{name}
    inner_end: int       # offset of \end
    end: int             # offset just after \end{name}
    parent: int | None   # index of the enclosing environment


def _envs(text: str) -> list[_Env]:
    """Every \\begin ... \\end pair, with nesting. Unbalanced ends are skipped."""
    found: list[_Env] = []
    stack: list[tuple[str, int, int, int]] = []   # name, start, inner, index in found
    for m in _BEGIN_END.finditer(text):
        kind, name = m.group(1), m.group(2)
        if kind == "begin":
            parent = stack[-1][3] if stack else None
            found.append(_Env(name, m.start(), m.end(), -1, -1, parent))
            stack.append((name, m.start(), m.end(), len(found) - 1))
        else:
            # pop to the matching begin, if there is one
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == name:
                    for _, _, _, idx in stack[k + 1:]:
                        e = found[idx]
                        e.inner_end, e.end = m.start(), m.start()   # unterminated: close here
                    idx = stack[k][3]
                    found[idx].inner_end, found[idx].end = m.start(), m.end()
                    del stack[k:]
                    break
    for _name, _start, _inner, idx in stack:
        # never closed: runs to the end of the text (indices stay valid for the parent links)
        found[idx].inner_end = found[idx].end = len(text)
    return found


def _ancestors(envs: list[_Env], i: int):
    p = envs[i].parent
    while p is not None and p < i:      # parents always come first; guards against any cycle
        yield p
        i, p = p, envs[p].parent


# ---------------------------------------------------------------------------------------------
# Finding and flattening the document

def _read_text(p: Path) -> str:
    try:
        data = p.read_bytes()
    except OSError:
        return ""
    if b"\x00" in data[:4096]:
        return ""            # binary
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _tex_files(root: Path) -> list[Path]:
    try:
        return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".tex", ".ltx"))
    except OSError:
        return []


def _resolve(root: Path, cur_dir: Path, name: str, extra_dirs: tuple[Path, ...] = ()) -> Path | None:
    name = name.strip().strip('"').strip()
    if not name or "#" in name or "\\" in name:
        return None
    rootr = root.resolve()
    for base in (root, cur_dir, *extra_dirs):
        for cand in (base / name, base / f"{name}.tex"):
            try:
                c = cand.resolve()
            except OSError:
                continue
            if c.is_file() and (c == rootr or rootr in c.parents):
                if c.suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".gz", ".zip"):
                    continue
                return c
    return None


def _find_main(root: Path, notes: list[str]) -> Path | None:
    texs = _tex_files(root)
    if not texs:
        return None
    # arXiv's own instructions win when present
    readme = root / "00README.json"
    if readme.is_file():
        try:
            data = json.loads(readme.read_text(errors="replace"))
            for s in data.get("sources", []):
                if s.get("usage") == "toplevel":
                    p = _resolve(root, root, s.get("filename", ""))
                    if p:
                        return p
        except (ValueError, AttributeError, TypeError):
            notes.append("00README.json could not be read")
    scored = []
    for p in texs:
        code = _strip_comments(_read_text(p))
        has_class = bool(re.search(r"\\documentclass", code))
        has_doc = bool(re.search(r"\\begin\s*\{document\}", code))
        if not (has_class or has_doc):
            continue
        refs = 0
        for m in _INPUT.finditer(code):
            name = m.group(2) or m.group(3) or ((m.group(5) or "") + (m.group(6) or ""))
            if _resolve(root, p.parent, name or ""):
                refs += 1
        stem = p.stem.lower()
        score = 100 * (has_class and has_doc) + 20 * has_doc + 10 * has_class + 5 * min(refs, 20)
        score += 15 * any(stem == h or stem.startswith(h) for h in _NAME_HINT)
        score -= 15 * any(h in stem for h in _NAME_PENALTY)
        score -= 3 * (len(p.relative_to(root).parts) - 1)
        scored.append((score, len(code), p))
    if not scored:
        # no document at all: take the largest .tex file
        notes.append("no file with \\documentclass or \\begin{document}; using the largest .tex file")
        return max(texs, key=lambda p: p.stat().st_size)
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    if len(scored) > 1:
        others = ", ".join(str(t[2].relative_to(root)) for t in scored[1:4])
        notes.append(f"several top-level candidates; using {scored[0][2].relative_to(root)} (also: {others})")
    return scored[0][2]


@dataclass
class _Doc:
    lines: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    live: set[Path] = field(default_factory=set)
    commented_inputs: list[tuple[int, Path]] = field(default_factory=list)  # (line index, file)


def _flatten(root: Path, path: Path, doc: _Doc, stack: tuple[Path, ...], notes: list[str]) -> None:
    if len(stack) > 30:
        notes.append(f"\\input nesting too deep at {path.name}")
        return
    try:
        rel = path.relative_to(root.resolve()).as_posix()
    except ValueError:
        rel = path.name
    doc.live.add(path)
    for line in _read_text(path).split("\n"):
        line = line.rstrip("\r")
        c = _comment_start(line)
        code = line if c < 0 else line[:c]
        if c >= 0 and not code.strip():
            # a commented-out \input: its tables are drafts if the file is not used elsewhere
            m = re.match(r"\s*(?:%\s*)+\\(?:input|include|subfile)\s*\{([^{}]+)\}", line)
            if m:
                target = _resolve(root, path.parent, m.group(1))
                if target:
                    doc.commented_inputs.append((len(doc.lines), target))
        if "\\" not in code or not _INPUT.search(code):
            doc.lines.append(line)
            doc.files.append(rel)
            continue
        pos = 0
        for m in _INPUT.finditer(code):
            if m.group(4):
                d, f = m.group(5) or "", m.group(6) or ""
                name = f"{d.rstrip('/')}/{f}" if d else f
                target = _resolve(root, path.parent, name, (path.parent / d,))
            else:
                name = m.group(2) if m.group(2) is not None else m.group(3)
                target = _resolve(root, path.parent, name or "")
            before = code[pos:m.start()]
            if before.strip():
                doc.lines.append(before)
                doc.files.append(rel)
            pos = m.end()
            if target is None:
                if name and "#" not in name and not name.lower().endswith((".bbl", ".pdf")):
                    notes.append(f"missing input file: {name} (from {rel})")
                continue
            if target in stack:
                notes.append(f"circular \\input of {target.name} skipped")
                continue
            _flatten(root, target, doc, stack + (target,), notes)
        rest = line[pos:]
        if rest.strip():
            doc.lines.append(rest)
            doc.files.append(rel)


# ---------------------------------------------------------------------------------------------
# User macros (simple \newcommand and \def), expanded inside tables, captions and the abstract

_PROTECTED = {
    "begin", "end", "caption", "captionof", "label", "section", "subsection", "chapter", "multicolumn",
    "multirow", "toprule", "midrule", "bottomrule", "hline", "cline", "cmidrule", "textbf", "textit",
    "emph", "underline", "item", "input", "include", "ref", "cite", "citep", "citet", "footnote",
    "url", "href", "newcommand", "renewcommand", "def", "appendix", "thetable", "tabularnewline",
    "makecell", "pm", "bf", "it", "rm", "sf", "tt", "sc", "small", "centering", "par", "the",
}
_NEWCMD = re.compile(
    r"\\(?:re)?newcommand\*?\s*\{?\s*\\([A-Za-z@]+)\s*\}?\s*(?:\[\s*(\d)\s*\])?\s*(?:\[([^\]]*)\])?\s*(?=\{)"
    r"|\\(?:providecommand|DeclareRobustCommand)\*?\s*\{?\s*\\([A-Za-z@]+)\s*\}?\s*(?:\[\s*(\d)\s*\])?\s*(?:\[([^\]]*)\])?\s*(?=\{)"
    r"|\\(?:g|e|x)?def\s*\\([A-Za-z@]+)\s*((?:#\d)*)\s*(?=\{)")


@dataclass
class _Macro:
    nargs: int
    default: str | None
    body: str


def _collect_macros(text: str) -> dict[str, _Macro]:
    macros: dict[str, _Macro] = {}
    for m in _NEWCMD.finditer(text):
        if m.group(1):
            name, nargs, default = m.group(1), int(m.group(2) or 0), m.group(3)
        elif m.group(4):
            name, nargs, default = m.group(4), int(m.group(5) or 0), m.group(6)
        else:
            name, nargs, default = m.group(7), len(re.findall(r"#\d", m.group(8) or "")), None
        r = _read_brace(text, m.end())
        if r is None:
            continue
        body = r[0]
        if (name in _PROTECTED or len(body) > 400 or "@" in name or
                re.search(r"\\(begin|end|def|newcommand|renewcommand|expandafter|csname|futurelet|let|"
                          r"ifx|ifdefined|ifthenelse|NewDocumentCommand|setlength|addtolength|"
                          r"usepackage|input|include)\b", body)):
            continue
        if re.search(rf"\\{re.escape(name)}(?![A-Za-z@])", body):
            continue                                   # recursive
        macros[name] = _Macro(nargs, default, body)    # a later \renewcommand wins
    return macros


def _expand_macros(text: str, macros: dict[str, _Macro], passes: int = 6) -> str:
    if not macros or "\\" not in text:
        return text
    pat = re.compile(r"\\(" + "|".join(sorted(map(re.escape, macros), key=len, reverse=True)) + r")(?![A-Za-z@])")
    limit = max(len(text) * 4, 20000)
    for _ in range(passes):
        changed = False
        out, pos = [], 0
        for m in pat.finditer(text):
            if m.start() < pos:
                continue
            mac = macros[m.group(1)]
            i = m.end()
            args: list[str] = []
            ok = True
            if mac.default is not None and mac.nargs > 0:
                r = _read_bracket(text, i)
                if r:
                    args.append(r[0])
                    i = r[1]
                else:
                    args.append(mac.default)
            while len(args) < mac.nargs:
                r = _read_arg(text, i)
                if r is None:
                    ok = False
                    break
                args.append(r[0])
                i = r[1]
            if not ok:
                continue
            body = mac.body
            for k, a in enumerate(args, 1):
                body = body.replace(f"#{k}", a)
            if mac.nargs == 0:
                # keep a following letter from fusing with the expansion: "\ours{}" or "\ours\ "
                j = i
                if text[j:j + 2] == "{}":
                    j += 2
                i = j
            out.append(text[pos:m.start()])
            out.append(body)
            pos = i
            changed = True
        if not changed:
            break
        out.append(text[pos:])
        text = "".join(out)
        if len(text) > limit:
            break
    return text


# ---------------------------------------------------------------------------------------------
# LaTeX to plain text

_SYMBOLS = {
    "pm": "±", "textpm": "±", "mp": "∓", "times": "×", "texttimes": "×", "approx": "≈", "sim": "~",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠", "lt": "<", "gt": ">",
    "uparrow": "↑", "downarrow": "↓", "Uparrow": "↑", "Downarrow": "↓", "rightarrow": "→", "to": "→",
    "leftarrow": "←", "Rightarrow": "⇒", "infty": "∞", "dag": "†", "dagger": "†", "ddag": "‡",
    "ddagger": "‡", "ast": "*", "star": "*", "checkmark": "✓", "cmark": "✓", "xmark": "✗",
    "textminus": "-", "textendash": "–", "textemdash": "—", "textless": "<", "textgreater": ">",
    "textasciitilde": "~", "textbar": "|", "textbackslash": "\\", "degree": "°", "textdegree": "°",
    "cdot": "·", "ldots": "…", "dots": "…", "cdots": "…", "textellipsis": "…", "S": "", "P": "",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "lambda": "λ", "mu": "μ", "sigma": "σ", "theta": "θ", "tau": "τ", "rho": "ρ", "pi": "π",
    "eta": "η", "phi": "φ", "psi": "ψ", "omega": "ω", "Delta": "Δ", "Sigma": "Σ", "Omega": "Ω",
    "ell": "ℓ", "textmu": "μ", "o": "ø", "O": "Ø", "ss": "ß", "ae": "æ", "AE": "Æ", "aa": "å",
    "AA": "Å", "l": "ł", "L": "Ł", "i": "ı", "j": "ȷ", "oe": "œ", "copyright": "©", "textregistered": "®",
    "texttrademark": "™", "euro": "€", "pounds": "£", "textdollar": "$", "%": "%", "&": "&", "_": "_",
    "#": "#", "$": "$", "{": "{", "}": "}", " ": " ", ",": "\u2009", ";": " ", ":": " ", ">": " ",
    "!": "", "-": "", "/": "", "@": "", "\\": " ", "newline": " ", "linebreak": " ", "quad": " ",
    "qquad": " ", "enspace": " ", "enskip": " ", "thinspace": "\u2009", "space": " ", "nobreakspace": " ",
    "wedge": "∧", "vee": "∨", "in": "∈", "cap": "∩", "cup": "∪", "prime": "′", "circ": "∘", "bullet": "•",
    "textbullet": "•", "triangle": "△", "blacktriangle": "▲", "heartsuit": "♥", "diamond": "◇",
    "sharp": "♯", "flat": "♭", "natural": "♮", "propto": "∝", "partial": "∂", "nabla": "∇", "sum": "Σ",
    "prod": "Π", "int": "∫", "log": "log", "exp": "exp", "max": "max", "min": "min", "arg": "arg",
}
_SWITCHES = {
    "bf", "it", "sf", "rm", "tt", "sc", "em", "sl", "up", "bfseries", "itshape", "scshape", "rmfamily",
    "sffamily", "ttfamily", "mdseries", "upshape", "slshape", "normalfont", "tiny", "scriptsize",
    "footnotesize", "small", "normalsize", "large", "Large", "LARGE", "huge", "Huge", "centering",
    "raggedright", "raggedleft", "hfill", "vfill", "hss", "protect", "displaystyle", "textstyle",
    "scriptstyle", "scriptscriptstyle", "boldmath", "unboldmath", "strut", "mathstrut", "noindent",
    "relax", "null", "nobreak", "xspace", "left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr",
    "Bigl", "Bigr", "middle", "limits", "nolimits", "smallskip", "medskip", "bigskip", "arraybackslash",
    "ignorespaces", "unskip", "par", "cr", "selectfont", "toprule", "midrule", "bottomrule", "hline",
    "hdashline", "addlinespace", "morecmidrules", "maketitle", "footnotemark", "bigstrut", "itemsep",
    "item", "centerline", "leavevmode", "hrule", "vrule", "newpage", "clearpage", "allowbreak",
    "sbox", "global", "makeatletter", "makeatother", "bgroup", "egroup", "hbadness", "vbadness",
    "tabularnewline", "endfirsthead", "endhead", "endfoot", "endlastfoot", "rowfont", "Xhline",
    "ul", "uline", "underbar",
}
_UNWRAP = {
    "textbf", "textit", "textsc", "textrm", "textsf", "texttt", "textup", "textmd", "textnormal", "textsl",
    "text", "textup", "mathrm", "mathbf", "mathit", "mathsf", "mathtt", "mathcal", "mathbb", "mathnormal",
    "mathfrak", "mathscr", "boldsymbol", "bm", "pmb", "emph", "underline", "uline", "ul", "uuline",
    "uwave", "sout", "xout", "st", "hl", "underbar", "mbox", "hbox", "fbox", "makebox", "framebox",
    "ensuremath", "operatorname", "mathop", "mathbin", "mathrel", "mathord", "overline", "widehat",
    "widetilde", "hat", "tilde", "bar", "vec", "dot", "ddot", "acute", "grave", "check", "breve",
    "mathring", "textls", "lowercase", "uppercase", "MakeUppercase", "MakeLowercase", "makecell",
    "thead", "shortstack", "Centerstack", "centering", "url", "nolinkurl", "path", "textsuperscript",
    "textsubscript", "noindent", "texorpdfstring", "underset", "overset", "smash", "boxed", "cellcolor",
    "small", "footnotesize", "scriptsize", "tiny", "large", "textcolor", "colorbox", "num", "SI", "si",
    "tablenum", "tnote", "bfseries", "specialcell", "tabincell", "stackanchor", "stackunder",
    "MakeTextUppercase", "lowercase", "textsuperscript", "detokenize", "unexpanded", "mathclap",
}
# command -> (number of arguments, index of the one kept); optional [..] args are skipped as they come
_KEEP_ARG = {"textcolor": (2, 1), "colorbox": (2, 1), "fcolorbox": (3, 2), "href": (2, 1),
             "scalebox": (2, 1), "resizebox": (3, 2), "raisebox": (2, 1), "parbox": (2, 1),
             "rotatebox": (2, 1), "adjustbox": (2, 1), "multicolumn": (3, 2), "hyperref": (1, 0),
             "tabincell": (2, 1), "underset": (2, 1), "overset": (2, 1), "texorpdfstring": (2, 0),
             "specialcell": (1, 0), "SI": (2, 0), "mathclap": (1, 0), "num": (1, 0), "tablenum": (1, 0),
             "stackunder": (2, 0), "stackanchor": (2, 0), "makebox": (1, 0), "framebox": (1, 0),
             "textsc": (1, 0), "colorlet": (2, 2), "xspace": (0, 0)}
_DROP = {
    "label": 1, "cite": 1, "citep": 1, "citet": 1, "citealp": 1, "citealt": 1, "citeauthor": 1,
    "citeyear": 1, "citeyearpar": 1, "parencite": 1, "textcite": 1, "autocite": 1, "footcite": 1,
    "Cite": 1, "Citep": 1, "Citet": 1, "citenum": 1, "footnote": 1, "footnotetext": 1, "tnote": 1,
    "vspace": 1, "hspace": 1, "phantom": 1, "hphantom": 1, "vphantom": 1, "rule": 2,
    "includegraphics": 1, "includesvg": 1, "cellcolor": 1, "rowcolor": 1, "color": 1, "setlength": 2,
    "addtolength": 2, "arrayrulecolor": 1, "fontsize": 2, "cmidrule": 1, "cline": 1, "cdashline": 1,
    "specialrule": 3, "index": 1, "nocite": 1, "thanks": 1, "orcidlink": 1, "captionsetup": 1,
    "hypersetup": 1, "setcounter": 2, "addtocounter": 2, "stepcounter": 1, "refstepcounter": 1,
    "renewcommand": 2, "newcommand": 2, "vskip": 0, "hskip": 0, "kern": 0, "hhline": 1, "Xhline": 1,
    "linespread": 1, "rowcolors": 3, "pagecolor": 1, "definecolor": 3, "multirowsetup": 0,
    "addvspace": 1, "enlargethispage": 1, "fnsymbol": 1, "arabic": 1, "roman": 1, "Roman": 1,
    "alph": 1, "Alph": 1, "label*": 1, "write": 0, "sisetup": 1, "rowstyle": 1, "rownumbers": 0,
    "caption": 1, "captionof": 2, "subcaption": 1, "includepdf": 1, "input": 1, "bibliography": 1,
    "bibliographystyle": 1, "marginpar": 1, "todo": 1, "fixme": 1, "ding": 1, "faIcon": 1,
    "multirowcell": 0,
}
_REFS = {"ref", "autoref", "cref", "Cref", "eqref", "pageref", "nameref", "vref", "Autoref",
         "subref", "crefrange", "labelcref", "hyperref*"}
_ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
            "=": "\u0304", ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b",
            "c": "\u0327", "k": "\u0328", "r": "\u030a", "b": "\u0331", "d": "\u0323"}
_CMD = re.compile(r"\\([A-Za-z@]+\*?|.)", re.S)


def _tex_to_text(s: str, refs: dict[str, str] | None = None, depth: int = 0) -> str:
    """Render a LaTeX fragment as plain text. Lossy on purpose; never raises."""
    if depth > 30:
        return ""
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            m = _CMD.match(s, i)
            if not m:
                i += 1
                continue
            name = m.group(1)
            i = m.end()
            bare = name.rstrip("*") if len(name) > 1 else name
            if name in ("(", ")", "[", "]"):
                continue
            if len(name) == 1 and name in _ACCENTS:
                r = _read_arg(s, i)
                if r is not None:
                    base = _tex_to_text(r[0], refs, depth + 1)
                    i = r[1]
                    out.append(unicodedata.normalize("NFC", base[:1] + _ACCENTS[name] + base[1:]) if base else "")
                continue
            if bare in ("begin", "end"):
                r = _read_brace(s, i)
                if r is None:
                    continue
                env = r[0].strip()
                i = r[1]
                if bare == "begin":
                    if env in TABULAR_ENVS:
                        i = _skip_opts(s, i)
                        if env in WIDTH_FIRST:
                            r2 = _read_brace(s, i)
                            i = r2[1] if r2 else i
                        r2 = _read_brace(s, i)
                        i = r2[1] if r2 else i
                    elif env == "minipage":
                        i = _skip_opts(s, i)
                        r2 = _read_brace(s, i)
                        i = r2[1] if r2 else i
                    elif env in ("adjustbox", "subtable", "subfigure"):
                        i = _skip_opts(s, i)
                        r2 = _read_brace(s, i)
                        i = r2[1] if r2 else i
                out.append(" ")
                continue
            if bare in _REFS:
                i = _skip_opts(s, i)
                r = _read_arg(s, i)
                if r is not None:
                    i = r[1]
                    keys = [k.strip() for k in r[0].split(",")]
                    out.append(", ".join((refs or {}).get(k, "?") for k in keys))
                continue
            if bare == "multirow":
                i = _skip_opts(s, i)
                for _ in range(2):
                    r = _read_arg(s, i)
                    if r is None:
                        break
                    i = _skip_opts(s, r[1])
                r = _read_arg(s, i)
                if r is not None:
                    out.append(_tex_to_text(r[0], refs, depth + 1))
                    i = r[1]
                continue
            if bare == "diagbox":
                i = _skip_opts(s, i)
                parts = []
                for _ in range(3):
                    r = _read_brace(s, i)
                    if r is None:
                        break
                    parts.append(_tex_to_text(r[0], refs, depth + 1).strip())
                    i = r[1]
                out.append(" / ".join(p for p in parts if p))
                continue
            if bare == "frac" or bare == "dfrac" or bare == "tfrac":
                a = _read_arg(s, i)
                b = _read_arg(s, a[1]) if a else None
                if a and b:
                    out.append(_tex_to_text(a[0], refs, depth + 1) + "/" + _tex_to_text(b[0], refs, depth + 1))
                    i = b[1]
                continue
            if bare == "sqrt":
                i = _skip_opts(s, i)
                r = _read_arg(s, i)
                if r:
                    out.append("√" + _tex_to_text(r[0], refs, depth + 1))
                    i = r[1]
                continue
            if bare == "verb":
                if i < n:
                    d = s[i]
                    j = s.find(d, i + 1)
                    if j > 0:
                        out.append(s[i + 1:j])
                        i = j + 1
                continue
            if bare in ("textsuperscript", "textsubscript"):
                r = _read_arg(s, i)
                if r is not None:
                    i = r[1]
                    out = _script(out, "^" if bare == "textsuperscript" else "_",
                                  _tex_to_text(r[0], refs, depth + 1).strip())
                continue
            if bare == "ding":
                r = _read_arg(s, i)
                if r is not None:
                    i = r[1]
                    out.append({"51": "✓", "52": "✓", "55": "✗", "56": "✗"}.get(r[0].strip(), ""))
                continue
            if bare in _KEEP_ARG:
                total, keep = _KEEP_ARG[bare]
                i = _skip_opts(s, i)
                for k in range(total):
                    r = _read_arg(s, i)
                    if r is None:
                        break
                    if k == keep:
                        out.append(_tex_to_text(r[0], refs, depth + 1))
                    i = _skip_opts(s, r[1]) if k < total - 1 else r[1]
                continue
            if bare in _DROP:
                i = _skip_opts(s, i)
                for _ in range(_DROP[bare]):
                    r = _read_arg(s, i)
                    if r is None:
                        break
                    i = _skip_opts(s, r[1])
                if bare in ("vskip", "hskip", "kern"):
                    mm = re.match(r"\s*-?[\d.]+\s*[a-z]{2}(\s*(plus|minus)\s*-?[\d.]+\s*[a-z]{2})*", s[i:])
                    if mm:
                        i += mm.end()
                continue
            if bare in _SYMBOLS:
                out.append(_SYMBOLS[bare])
                continue
            if bare in _SWITCHES:
                continue
            if bare in _UNWRAP:
                i = _skip_opts(s, i)
                r = _read_arg(s, i)
                if r is not None:
                    out.append(_tex_to_text(r[0], refs, depth + 1))
                    i = r[1]
                continue
            # unknown command: drop it, keep the text of a braced argument that follows
            j = i
            while j < n and s[j] in " \t":
                j += 1
            if j < n and s[j] == "[" and len(name) > 1:
                j = _skip_opts(s, j)
            if j < n and s[j] == "{" and len(name) > 1:
                r = _read_brace(s, j)
                if r is not None:
                    out.append(_tex_to_text(r[0], refs, depth + 1))
                    i = r[1]
            continue
        if c in "{}$":
            i += 1
            continue
        if c == "~":
            out.append(" ")
            i += 1
            continue
        if c == "&":
            out.append(" ")
            i += 1
            continue
        if c in "^_":
            i += 1
            r = _read_arg(s, i)
            if r is None:
                continue
            i = r[1]
            out = _script(out, c, _tex_to_text(r[0], refs, depth + 1).strip())
            continue
        if c == "-" and s.startswith("---", i):
            out.append("—")
            i += 3
            continue
        if c == "-" and s.startswith("--", i):
            out.append("–")
            i += 2
            continue
        if c == "`" and s.startswith("``", i):
            out.append('"')
            i += 2
            continue
        if c == "'" and s.startswith("''", i):
            out.append('"')
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _script(out: list[str], kind: str, inner: str) -> list[str]:
    """A superscript or subscript after the text so far: exponent, spread, or a footnote mark."""
    sofar = "".join(out)
    if kind == "^":
        exp = inner.replace("\u2212", "-").replace(" ", "")
        if re.fullmatch(r"[-+]?\d+", exp):
            m10 = re.search(r"(\d[\d.]*)\s*[×x·]\s*10\s*$", sofar)
            if m10:
                return [sofar[:m10.end(1)] + "e" + exp]
            if re.search(r"(?:^|[^\d.])10\s*$", sofar):
                return [re.sub(r"10\s*$", "1e" + exp, sofar)]
            if re.search(r"\d[eE]$", sofar):
                return [sofar + exp]
        if "±" in inner:
            return [sofar + " " + inner]
        return [sofar]           # a footnote mark or decoration
    # subscript: a spread printed small after a number, "85.1_{\pm 0.2}" or "85.1_{0.2}"
    mm = re.fullmatch(r"\(?\s*(±)?\s*(\d+(?:\.\d+)?)\s*\)?", inner)
    if mm and re.search(r"\d\s*$", sofar):
        return [sofar + " ±" + mm.group(2)]
    if inner.startswith("±"):
        return [sofar + " " + inner]
    return [sofar + inner]


def _tidy(text: str) -> str:
    text = text.replace("\u2212", "-").replace("\u00a0", " ")
    text = re.sub(r"(?<=\d)\u2009(?=\d)", "", text)
    text = text.replace("\u2009", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s+([,.;:](?:\s|$))", r"\1", text)
    return text


def clean(s: str, refs: dict[str, str] | None = None) -> str:
    """Plain text of a LaTeX fragment (exposed for other modules and tests)."""
    return _tidy(_tex_to_text(s, refs))


# ---------------------------------------------------------------------------------------------
# Cells

_BOLD = re.compile(r"\\(textbf|bf|bfseries|mathbf|boldsymbol|bm|pmb|boldmath)(?![A-Za-z@])")
_UNDER = re.compile(r"\\(underline|uline|ul|uuline|underbar)(?![A-Za-z@])")
_NUM = re.compile(
    r"^\s*(?:[~≈<>≤≥]\s*)?"
    r"([-+]?(?:\d{1,3}(?:,\d{3})+(?![\d])|\d+)(?:\.\d+)?|[-+]?\.\d+)"
    r"(?:\s*[eE]\s*([-+]?\d+))?")
_MARGIN = re.compile(r"\(\s*([+\-↑↓])\s*(\d+(?:\.\d+)?|\.\d+)\s*%?\s*\)")
_PM = re.compile(r"(?:±|\+/-|\+-)\s*(\d+(?:\.\d+)?|\.\d+)")
_MARKERS = re.compile(r"[\s*†‡§¶]+$")


def _first_value(text: str) -> float | None:
    t = text.replace("\u2212", "-")
    t = re.sub(r"^([(\[]?)\s*[–—]\s*(?=\d)", r"\1-", t)      # en dash used as a minus sign
    m = _NUM.match(t)
    if not m:
        return None
    rest = t[m.end():]
    if re.match(r"\s*[A-Za-z]", rest):
        unit = re.match(r"\s*([A-Za-z]+)", rest).group(1)
        if unit not in ("k", "K", "M", "B", "G", "T", "x", "X", "pp", "ms", "s", "h", "GB", "MB",
                        "TB", "KB", "bp", "kb", "Mb", "kbp", "Mbp", "min", "hrs", "days"):
            return None
    if re.match(r"\s*(?:-|–|—|to|~)\s*\d", rest) and "(" not in rest[:3]:
        return None                                   # a range such as "0-0.2"
    if re.match(r"-[A-Za-z]", rest):
        return None                                   # "4-bit", "8-shot"
    num = m.group(1).replace(",", "")
    try:
        v = float(num)
        if m.group(2):
            v = float(f"{num}e{m.group(2)}")
    except ValueError:
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _cell_info(raw: str, refs: dict[str, str]) -> tuple[str, float | None, bool, bool, float | None, float | None]:
    bold = bool(_BOLD.search(raw))
    under = bool(_UNDER.search(raw))
    text = clean(raw, refs)
    text = _MARKERS.sub("", text) if not re.fullmatch(r"[*†‡§¶\s]+", text) else text
    text = text.strip()
    value = _first_value(text)
    margin = None
    mm = _MARGIN.search(text)
    if mm:
        sign = -1.0 if mm.group(1) in "-↓" else 1.0
        margin = sign * float(mm.group(2))
    pm = None
    mp = _PM.search(text)
    if mp:
        pm = float(mp.group(1))
    return text, value, bold, under, margin, pm


# ---------------------------------------------------------------------------------------------
# Tabular bodies: rows, rules and cells

def _split_top(s: str, sep: str) -> list[str]:
    """Split at brace depth 0 and outside nested environments.

    sep "row" splits on \\\\ (with optional * and [len]) and \\tabularnewline; sep "cell" on &.
    """
    parts: list[str] = []
    depth = envd = 0
    start = i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            if i + 1 < n and s[i + 1] == "\\":
                if sep == "row" and depth == 0 and envd == 0:
                    parts.append(s[start:i])
                    j = i + 2
                    if j < n and s[j] == "*":
                        j += 1
                    k = _skip_ws(s, j)
                    if k < n and s[k] == "[":
                        r = _read_bracket(s, k)
                        if r and re.fullmatch(r"\s*-?[\d.]*\s*[a-z]*\s*(\\[A-Za-z]+)?\s*", r[0]):
                            j = r[1]
                    start = i = j
                    continue
                i += 2
                continue
            m = _CMD.match(s, i)
            if m:
                name = m.group(1)
                if name == "begin":
                    envd += 1
                elif name == "end":
                    envd = max(0, envd - 1)
                elif sep == "row" and name in ("tabularnewline", "cr") and depth == 0 and envd == 0:
                    parts.append(s[start:i])
                    start = i = m.end()
                    continue
                i = m.end()
                continue
            i += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
        elif c == "&" and sep == "cell" and depth == 0 and envd == 0:
            parts.append(s[start:i])
            start = i + 1
        i += 1
    parts.append(s[start:])
    return parts


_FULL_RULES = {"toprule", "midrule", "bottomrule", "hline", "hdashline", "specialrule", "Xhline",
               "hhline", "thickhline", "firsthline", "lasthline", "Hline", "Midrule", "hlineB",
               "toprule*", "midrule*", "bottomrule*", "hline*", "thickline", "dhline", "doublerulesep"}
_PART_RULES = {"cmidrule", "cline", "cdashline", "cmidrulewidth", "morecmidrules", "Cline", "clineB"}
_ROW_DECOR = {"rowcolor", "addlinespace", "vspace", "noalign", "arrayrulecolor", "rowfont", "bigstrut",
              "abovestrut", "belowstrut", "smallskip", "medskip", "bigskip", "rowcolors", "hiderowcolors",
              "showrowcolors", "rule", "setlength", "linespread", "rowstyle", "vskip", "strut", "par",
              "centering", "small", "footnotesize", "scriptsize", "tiny", "normalsize", "selectfont",
              "rowcolor*", "relax", "pagebreak", "nopagebreak", "newpage", "label", "endfirsthead",
              "endhead", "endfoot", "endlastfoot", "hdashline", "TopRule", "MidRule", "BottomRule"}
_DECOR_ARGS = {"rowcolor": 1, "rowcolor*": 1, "arrayrulecolor": 1, "rowfont": 1, "noalign": 1,
               "vspace": 1, "rowcolors": 3, "rule": 2, "setlength": 2, "linespread": 1, "rowstyle": 1,
               "specialrule": 3, "Xhline": 1, "hhline": 1, "cmidrule": 1, "cline": 1, "cdashline": 1,
               "Cline": 2, "clineB": 2, "hlineB": 1, "cmidrulewidth": 1, "label": 1, "addlinespace": 0,
               "vskip": 0}


_OPT_RULES = {"toprule", "midrule", "bottomrule", "cmidrule", "cmidrule*", "addlinespace", "rowcolor",
              "rowcolor*", "rowcolors", "specialrule", "hlineB", "Xhline", "arrayrulecolor", "toprule*",
              "midrule*", "bottomrule*"}


def _strip_rules(chunk: str) -> tuple[str, bool, bool]:
    """Remove rule and row-decoration commands at the start of a row. Returns (rest, full, partial)."""
    full = partial = False
    i = 0
    n = len(chunk)
    while True:
        i = _skip_ws(chunk, i)
        if i >= n or chunk[i] != "\\":
            break
        m = _CMD.match(chunk, i)
        if not m:
            break
        name = m.group(1)
        if name in _FULL_RULES or name in _PART_RULES or name in _ROW_DECOR:
            j = m.end()
            takes_opt = name in _OPT_RULES
            takes_trim = name in ("cmidrule", "cmidrule*", "cdashline")

            def opts(j: int) -> int:
                while True:
                    r = (_read_bracket(chunk, j) if takes_opt else None) or \
                        (_read_bracket(chunk, j, "(", ")") if takes_trim else None)
                    if r is None:
                        return j
                    j = r[1]
            j = opts(j)
            for _ in range(_DECOR_ARGS.get(name, 0)):
                r = _read_arg(chunk, j)
                if r is None:
                    break
                j = opts(r[1])
            if name == "vskip":
                mm = re.match(r"\s*-?[\d.]+\s*[a-z]{2}", chunk[j:])
                if mm:
                    j += mm.end()
            if name in _FULL_RULES or (name == "noalign" and "hrule" in chunk[m.end():j]):
                full = True
            elif name in _PART_RULES:
                partial = True
            i = j
            continue
        break
    return chunk[i:], full, partial


@dataclass
class _Slot:
    raw: str
    first: bool = True      # False for the 2nd..nth column of a \multicolumn
    carried: bool = False   # filled from a \multirow above (or below, for negative spans)
    span: int = 1


def _parse_multicolumn(raw: str) -> tuple[int, str] | None:
    m = re.match(r"\s*\\multicolumn\s*", raw)
    if not m:
        return None
    a = _read_arg(raw, m.end())
    b = _read_arg(raw, a[1]) if a else None
    c = _read_arg(raw, b[1]) if b else None
    if not (a and b and c):
        return None
    try:
        span = int(a[0].strip())
    except ValueError:
        span = 1
    tail = raw[c[1]:]
    return max(1, min(span, 50)), c[0] + tail


def _parse_multirow(raw: str) -> tuple[int, str] | None:
    m = re.search(r"\\multirow(?:cell)?(?![A-Za-z@])\s*", raw)
    if not m:
        return None
    prefix = raw[:m.start()].strip()
    # only formatting commands may come before it, such as \cellcolor{gray}
    if prefix and not re.fullmatch(r"(\\[A-Za-z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?\s*)*", prefix):
        return None
    i = _skip_opts(raw, m.end())
    a = _read_arg(raw, i)
    if a is None:
        return None
    try:
        n = int(re.sub(r"[^\d\-]", "", a[0]) or "1")
    except ValueError:
        n = 1
    if "multirowcell" in m.group(0):
        i = _skip_opts(raw, a[1])
        c = _read_arg(raw, i)
        if c is None:
            return None
        return n, raw[:m.start()] + c[0] + raw[c[1]:]
    i = _skip_opts(raw, a[1])
    b = _read_arg(raw, i)
    if b is None:
        return None
    i = _skip_opts(raw, b[1])
    c = _read_arg(raw, i)
    if c is None:
        return None
    return max(-50, min(n, 50)), raw[:m.start()] + c[0] + raw[c[1]:]


@dataclass
class _Grid:
    header: list[str]
    label_header: str
    rows: list[str]
    cells: list[Cell]
    notes: list[str]


def _dedupe(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for nm in names:
        if nm in seen:
            seen[nm] += 1
            new = f"{nm} ({seen[nm]})"
            while new in seen:
                seen[nm] += 1
                new = f"{nm} ({seen[nm]})"
            seen[new] = 1
            out.append(new)
        else:
            seen[nm] = 1
            out.append(nm)
    return out


_CHECKS = {"✓", "✗", "✔", "✘", "×", "✓✓", "o", "-✓"}


def _parse_tabular(body: str, refs: dict[str, str]) -> _Grid:
    notes: list[str] = []
    entries: list[tuple[list[str], bool]] = []
    pending = False
    for chunk in _split_top(body, "row"):
        rest, full, _partial = _strip_rules(chunk)
        pending = pending or full
        # trailing rules inside the same chunk (no \\ before \bottomrule at the very end)
        if not rest.strip():
            continue
        cells = _split_top(rest, "cell")
        entries.append((cells, pending))
        pending = False

    # grid with \multicolumn and \multirow expanded
    grid: list[list[_Slot]] = []
    carry: dict[int, list] = {}
    for cells, _rule in entries:
        row: list[_Slot] = []
        new_carry: dict[int, list] = {}
        for raw in cells:
            raw = raw.strip()
            span, inner = 1, raw
            mc = _parse_multicolumn(raw)
            if mc:
                span, inner = mc
            mr = _parse_multirow(inner)
            col0 = len(row)
            if mr:
                n, inner = mr
                for k in range(span):
                    if n > 1:
                        new_carry[col0 + k] = [inner, n - 1]
                    elif n < -1:
                        # printed at the bottom of its span: fill the rows above
                        for back in range(1, -n):
                            if len(grid) - back < 0:
                                break
                            prev = grid[len(grid) - back]
                            while len(prev) <= col0 + k:
                                prev.append(_Slot("", carried=True))
                            if not prev[col0 + k].raw.strip():
                                prev[col0 + k] = _Slot(inner, carried=True)
            for k in range(span):
                row.append(_Slot(inner, first=(k == 0), span=span))
        for col, (text, left) in list(carry.items()):
            if left <= 0:
                continue
            while len(row) <= col:
                row.append(_Slot(""))
            if not row[col].raw.strip() or _is_blank(row[col].raw):
                row[col] = _Slot(text, carried=True)
            new_carry.setdefault(col, [text, left - 1])
        carry = {c: v for c, v in new_carry.items() if v[1] > 0}
        grid.append(row)

    if not grid:
        return _Grid([], "", [], [], ["empty tabular"])

    ncols = max(len(r) for r in grid)
    for r in grid:
        while len(r) < ncols:
            r.append(_Slot(""))

    info: dict[tuple[int, int], tuple] = {}

    def cell(r: int, c: int):
        key = (r, c)
        if key not in info:
            info[key] = _cell_info(grid[r][c].raw, refs) if grid[r][c].raw.strip() else ("", None, False, False, None, None)
        return info[key]

    # header rows: everything before the first full rule that has content above and below it
    h = None
    for i in range(1, len(entries)):
        if entries[i][1]:
            h = i
            break
    if h is None:
        h = 1
        first_vals = sum(1 for c in range(1, ncols) if cell(0, c)[1] is not None)
        if ncols > 1 and first_vals > (ncols - 1) / 2:
            h = 0
            notes.append("no header row found")
    if h >= len(grid):
        h = min(1, len(grid) - 1) if len(grid) > 1 else len(grid)

    def is_group(r: int) -> bool:
        nonblank = [c for c in range(ncols) if grid[r][c].first and cell(r, c)[0]]
        if len(nonblank) != 1 or nonblank[0] != 0:
            return False
        return ncols >= 3 or grid[r][0].span > 1

    def numeric_row(r: int) -> bool:
        # data, not header: a number, or a check mark in a feature-comparison table
        return any(grid[r][c].first and not grid[r][c].carried and
                   (cell(r, c)[1] is not None or cell(r, c)[0] in _CHECKS)
                   for c in range(1, ncols))

    # blocks of rows between full rules that hold no numbers continue the header:
    # "CIFAR-10" / "Discrete" / "Method & FID & IS" each between \hline rules
    skip_in_header: set[int] = set()
    if 0 < h < len(grid):
        starts = [i for i in range(h, len(entries)) if entries[i][1]] + [len(grid)]
        block_starts = [h] + [b for b in starts if b > h]
        pending: list[int] = []
        for a, b in zip(block_starts, block_starts[1:]):
            rows_ab = [r for r in range(a, b) if any(cell(r, c)[0] for c in range(ncols))]
            if not rows_ab:
                continue
            if b >= len(grid) or any(numeric_row(r) for r in rows_ab):
                break
            if not any(numeric_row(r) for r in range(b, len(grid))):
                break
            if all(is_group(r) for r in rows_ab):
                # only group titles: part of the header if a header row follows, else the body
                pending += rows_ab
                continue
            skip_in_header.update(pending)
            skip_in_header.update(r for r in rows_ab if is_group(r))
            pending = []
            h = b

    for _fold in range(3):
        body_rows = [r for r in range(h, len(grid)) if any(cell(r, c)[0] for c in range(ncols))]
        data_rows = [r for r in body_rows if not is_group(r)]
        has_vals = any(cell(r, c)[1] is not None and not grid[r][c].carried
                       for r in data_rows for c in range(ncols))
        k = 1
        if has_vals:
            while k < ncols - 1 and not any(cell(r, k)[1] is not None and not grid[r][k].carried
                                            for r in data_rows):
                k += 1
            # a label column must hold text somewhere; a column of blanks belongs to the data
            while k > 1 and not any(cell(r, k - 1)[0] for r in data_rows):
                k -= 1
        names = []
        for c in range(ncols):
            parts: list[str] = []
            for r in range(h):
                if r in skip_in_header:
                    continue
                t = cell(r, c)[0]
                if t and (not parts or parts[-1] != t):
                    parts.append(t)
            names.append(" / ".join(parts))
        data_names = names[k:]
        dup = len(set(n for n in data_names if n)) < len([n for n in data_names if n])
        if dup and data_rows:
            r0 = data_rows[0]
            vals = [cell(r0, c) for c in range(k, ncols)]
            if all(v[1] is None for v in vals) and sum(1 for v in vals if v[0]) >= 2 and r0 == body_rows[0]:
                h = r0 + 1
                continue
        break

    def row_labels(kk: int) -> tuple[list[str], list[str], list[int]]:
        labels: list[str] = []
        groups: list[str] = []
        row_ids: list[int] = []
        group = ""
        prev_parts = [""] * kk
        for r in range(h, len(grid)):
            if not any(cell(r, c)[0] for c in range(ncols)):
                continue
            if is_group(r):
                group = cell(r, 0)[0]
                prev_parts = [""] * kk
                continue
            parts = [cell(r, c)[0] for c in range(kk)]
            for c in range(kk - 1):
                if not parts[c] and prev_parts[c]:
                    parts[c] = prev_parts[c]           # visual grouping: blank means "same as above"
            prev_parts = parts
            if kk > 1:
                # several label columns: a blank one is a value too ("no carry-over"), keep its place
                label = " / ".join(p or "–" for p in parts)
            else:
                label = parts[0] if parts else ""
            if not label:
                label = labels[-1] if labels else f"row {r + 1}"
            labels.append(label)
            groups.append(group)
            row_ids.append(r)
        return labels, groups, row_ids

    labels, groups, row_ids = row_labels(k)
    if len(set(labels)) < len(labels):
        # "Transformer, 1k" and "Transformer, 32k": a short identifier column next to the label
        # (a length, a size, a split) makes the rows unique, so it belongs to the label
        for extra in (1, 2):
            kk = k + extra
            if kk >= ncols:
                break
            short = all(len(cell(r, c)[0]) <= 14 for r in row_ids for c in range(k, kk))
            filled = all(sum(1 for r in row_ids if cell(r, c)[0]) >= 0.8 * len(row_ids) for c in range(k, kk))
            if not (short and filled):
                break
            l2, g2, r2 = row_labels(kk)
            if len(set(l2)) == len(l2):
                k = kk
                labels, groups, row_ids = l2, g2, r2
                break

    label_header = " / ".join(n for n in names[:k] if n)
    cols = [n if n else f"column {c + 1}" for c, n in enumerate(names)][k:]
    cols = _dedupe(cols)
    counts: dict[str, int] = {}
    for lb in labels:
        counts[lb] = counts.get(lb, 0) + 1
    labels = [f"{g} / {lb}" if counts[lb] > 1 and g else lb for lb, g in zip(labels, groups)]
    labels = _dedupe(labels)

    cells_out: list[Cell] = []
    for label, r in zip(labels, row_ids):
        for ci, c in enumerate(range(k, ncols)):
            slot = grid[r][c]
            if slot.carried or not slot.first:
                continue
            text, value, bold, under, margin, pm = cell(r, c)
            if not text:
                continue
            cells_out.append(Cell(row=label, column=cols[ci], raw=slot.raw, text=text, value=value,
                                  bold=bold, underline=under, margin=margin, pm=pm))
    return _Grid(cols, label_header, labels, cells_out, notes)


def _is_blank(raw: str) -> bool:
    return not clean(raw)


# ---------------------------------------------------------------------------------------------
# Direction of the metric

_LOWER = re.compile(r"\b(lower|smaller|less)\s+(is|are|values?\s+(is|are))\s+better\b|\blower\s+the\s+better\b|"
                    r"\b(perplexity|ppl|error|errors|loss|fid|wer|cer|mse|mae|rmse|nll|bpd|bits[- ]per|"
                    r"latency|edit distance|kl divergence|ece)\b", re.I)
_HIGHER = re.compile(r"\b(higher|larger|greater|more)\s+(is|are|values?\s+(is|are))\s+better\b|\bhigher\s+the\s+better\b|"
                     r"\b(accuracy|acc|f1|f1-score|mcc|auc|auroc|auprc|au-roc|bleu|rouge|precision|recall|"
                     r"top-1|top-5|correlation|spearman|pearson|exact match|pass@\d+|ndcg|r2|"
                     r"success rate|win rate|resolved|bertscore|meteor|cider|psnr|ssim|iou|miou|dice)\b", re.I)
_NOT_METRIC = re.compile(r"standard errors?|error bars?|standard deviations?|std\.? errors?|sem\b", re.I)


def _direction(caption_raw: str, caption: str, header: list[str]) -> bool | None:
    text = f"{caption} {' '.join(header)}"
    raw = caption_raw + " " + " ".join(header)
    down = "↓" in text or "\\downarrow" in raw
    up = "↑" in text or "\\uparrow" in raw
    explicit_low = re.search(r"\b(lower|smaller|less)\b[^.;:()]{0,40}\b(better|best)\b", text, re.I)
    explicit_high = re.search(r"\b(higher|larger|greater|bigger)\b[^.;:()]{0,40}\b(better|best)\b", text, re.I)
    if (explicit_low or down) and not (explicit_high or up):
        return True
    if (explicit_high or up) and not (explicit_low or down):
        return False
    if explicit_low or explicit_high or up or down:
        return None
    text = _NOT_METRIC.sub(" ", text)
    low = bool(_LOWER.search(text))
    high = bool(_HIGHER.search(text))
    if low and not high:
        return True
    if high and not low:
        return False
    return None


# ---------------------------------------------------------------------------------------------
# Floats and their tabulars

@dataclass
class _Float:
    env: str
    offset: int          # where \begin{env} sits in the flattened document
    body: str            # content between \begin{env} and \end{env}
    file: str
    commented: bool
    numbers: list[str | None] = field(default_factory=list)   # one per numbered caption, in order
    context_caption: str | None = None   # for a commented tabular inside a printed float
    context_label: str | None = None
    context_number: str | None = None


_CAPTION = re.compile(r"\\(caption|captionof|subcaption|subcaptionbox|subfloat|subtable|sidesubfloat)(\*?)(?![A-Za-z@])")


def _captions_in(body: str) -> list[tuple[int, int, str, bool, str]]:
    """(start, end, raw text, numbered, kind) for every caption-like command in a float body."""
    found = []
    for m in _CAPTION.finditer(body):
        cmd, star = m.group(1), m.group(2)
        i = m.end()
        if cmd == "captionof":
            t = _read_brace(body, i)
            if t is None:
                continue
            if t[0].strip() not in ("table", "table*"):
                continue
            i = t[1]
            i = _skip_opts(body, i)
            r = _read_brace(body, i)
            if r:
                found.append((m.start(), r[1], r[0], not star, "caption"))
            continue
        if cmd in ("subfloat", "sidesubfloat", "subtable"):
            r = _read_bracket(body, i)
            if r is not None:
                # a second optional argument is the list-of-tables text; the first is the sub-caption
                r2 = _read_bracket(body, r[1])
                text = r2[0] if r2 else r[0]
                found.append((m.start(), r[1], text, False, "sub"))
            continue
        if cmd == "subcaptionbox":
            i = _skip_opts(body, i)
            r = _read_brace(body, i)
            if r:
                found.append((m.start(), r[1], r[0], False, "sub"))
            continue
        i = _skip_opts(body, i)
        r = _read_brace(body, i)
        if r is None:
            continue
        found.append((m.start(), r[1], r[0], cmd == "caption" and not star, "caption" if cmd == "caption" else "sub"))
    return found


def _float_number_count(body: str) -> int:
    """How many table numbers a float uses: its numbered captions outside sub-tables."""
    envs = _envs(body)
    subs = [(e.start, e.end) for e in envs if e.name in SUB_GROUP_ENVS]
    n = 0
    for start, _end, _t, numbered, kind in _captions_in(body):
        if numbered and kind == "caption" and not any(a <= start < b for a, b in subs):
            n += 1
    return n


def _tabular_body(body: str, env: _Env | None, name: str) -> str:
    """The rows of a tabular: its content after the column specification."""
    if env is None:
        content = body
    else:
        content = body[env.inner:env.inner_end]
    i = _skip_opts(content, 0)
    if name in WIDTH_FIRST:
        r = _read_brace(content, i)
        i = r[1] if r else i
    if name == "tabu":
        mm = re.match(r"\s*(?:to|spread)\s*[^{]*", content[i:])
        if mm:
            i += mm.end()
    r = _read_brace(content, i)
    if r:
        i = r[1]
    if name.startswith("NiceTabular"):
        i = _skip_opts(content, i)
    return content[i:]


def _longtable_rows(text: str) -> tuple[str, str | None, str | None]:
    """Rows of a longtable, with its caption and label taken out. Returns (rows, caption raw, label)."""
    caption = label = None
    m = re.search(r"\\caption\*?(?![A-Za-z@])", text)
    if m:
        i = _skip_opts(text, m.end())
        r = _read_brace(text, i)
        if r:
            caption = r[0]
            j = r[1]
            mm = re.match(r"\s*(\\label\s*\{[^{}]*\}\s*)?(\\\\|\\tabularnewline)?", text[j:])
            if mm and mm.group(1):
                label = re.search(r"\{([^{}]*)\}", mm.group(1)).group(1)
            end = j + (mm.end() if mm else 0)
            text = text[:m.start()] + text[end:]
    lm = re.search(r"\\label\s*\{([^{}]*)\}", text)
    if lm:
        label = label or lm.group(1)
        text = text[:lm.start()] + text[lm.end():]
    # keep the first head and the body; drop repeated heads and feet
    marks = list(re.finditer(r"\\(endfirsthead|endhead|endfoot|endlastfoot)(?![A-Za-z@])", text))
    if marks:
        kinds = [mk.group(1) for mk in marks]
        kept, pos = [], 0
        for mk in marks:
            seg = text[pos:mk.start()]
            if mk.group(1) == "endfirsthead" or (mk.group(1) == "endhead" and "endfirsthead" not in kinds):
                kept.append(seg)
            pos = mk.end()
        kept.append(text[pos:])
        text = "\\\\".join(s.rstrip().removesuffix("\\\\") for s in kept)
    return text, caption, label


def _parse_float(fl: _Float, version: str, macros: dict[str, _Macro], refs: dict[str, str],
                 file_index: int) -> list[ParsedTable]:
    body = _expand_macros(fl.body, macros)
    envs = _envs(body)
    notes: list[str] = []

    # tabulars at the top level (a tabular inside a cell belongs to that cell)
    tabs: list[tuple[_Env | None, str]] = []
    if fl.env in SELF_TABULAR:
        rows, cap_raw, lab = _longtable_rows(_tabular_body(body, None, fl.env))
        tabs.append((None, rows))
        captions = [(0, 0, cap_raw, True, "caption")] if cap_raw is not None else []
        labels = [(0, lab)] if lab else []
    else:
        for i, e in enumerate(envs):
            if e.name in TABULAR_ENVS and not any(envs[a].name in TABULAR_ENVS for a in _ancestors(envs, i)):
                tabs.append((e, _tabular_body(body, e, e.name)))
        captions = _captions_in(body)
        labels = [(m.start(), m.group(1).strip()) for m in re.finditer(r"\\label\s*\{([^{}]*)\}", body)]
    if not tabs:
        return []

    # groups: minipages and sub-tables, plus \subfloat-style commands, each with its own caption
    groups: list[tuple[int, int, str]] = [(e.start, e.end, e.name) for e in envs if e.name in GROUP_ENVS]
    for m in re.finditer(r"\\(subfloat|sidesubfloat|subcaptionbox|subtable)(?![A-Za-z@])", body):
        i = m.end()
        i = _skip_opts(body, i)
        if m.group(1) == "subcaptionbox":
            r = _read_brace(body, i)
            i = r[1] if r else i
            i = _skip_opts(body, i)
        r = _read_brace(body, i)
        if r:
            groups.append((m.start(), r[1], "sub"))

    def group_of(pos: int) -> tuple[int, int, str] | None:
        inside = [g for g in groups if g[0] <= pos < g[1]]
        return min(inside, key=lambda g: g[1] - g[0]) if inside else None

    # numbers for numbered captions, in order
    numbered = [c for c in captions if c[3] and c[4] == "caption" and not any(
        g[2] in SUB_GROUP_ENVS and g[0] <= c[0] < g[1] for g in groups)]
    num_of: dict[int, str | None] = {}
    for k, c in enumerate(numbered):
        num_of[c[0]] = fl.numbers[k] if k < len(fl.numbers) else None

    top_caps = [c for c in captions if group_of(c[0]) is None]
    main_cap = next((c for c in top_caps if c[4] == "caption"), top_caps[0] if top_caps else None)
    if main_cap is None and numbered:
        main_cap = numbered[0]
    top_labels = [lb for lb in labels if group_of(lb[0]) is None]
    main_label = top_labels[0][1] if top_labels else (labels[0][1] if len(labels) == 1 else None)

    out: list[ParsedTable] = []
    for ti, (env, rows_text) in enumerate(tabs):
        pos = env.start if env is not None else 0
        g = group_of(pos)
        cap = main_cap
        sub_cap = None
        label = main_label
        if g is not None:
            in_g = [c for c in captions if g[0] <= c[0] < g[1]]
            if in_g:
                if g[2] in SUB_GROUP_ENVS or g[2] == "sub" or not in_g[0][3]:
                    sub_cap = in_g[0]
                else:
                    cap = in_g[0]
            lab_g = [lb for lb in labels if g[0] <= lb[0] < g[1]]
            if lab_g:
                label = lab_g[0][1]
        cap_raw = cap[2] if cap else (fl.context_caption or "")
        caption = clean(cap_raw, refs)
        if sub_cap is not None:
            sub = clean(sub_cap[2], refs)
            caption = f"{caption} ({sub})" if caption and sub else (caption or sub)
        number = None
        if not fl.commented:
            if cap is not None and cap[0] in num_of:
                number = num_of[cap[0]]
            elif numbered:
                number = num_of.get(numbered[0][0])
        elif fl.context_number:
            number = None
        if label is None and fl.context_label:
            label = fl.context_label
        try:
            grid = _parse_tabular(rows_text, refs)
        except Exception as e:      # one bad table never stops the rest
            log.exception("tabular parse failed")
            grid = _Grid([], "", [], [], [f"tabular parse failed: {type(e).__name__}: {e}"])
        if label:
            key = label
        else:
            key = f"{fl.file}#{file_index}"
        if len(tabs) > 1 and not (g is not None and label and label != main_label):
            key = f"{key}#{ti + 1}"
        out.append(ParsedTable(
            version=version, key=key, label=label, number=number, caption=caption, file=fl.file,
            env=fl.env, commented=fl.commented, header=grid.header, rows=grid.rows, cells=grid.cells,
            lower_is_better=_direction(cap_raw, caption, grid.header), position=fl.offset,
            notes=notes + grid.notes))
    return out


# ---------------------------------------------------------------------------------------------
# Display numbers: a small simulation of LaTeX's table counter

def _alph(n: int) -> str:
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _roman(n: int) -> str:
    vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
            (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


class _Counters:
    def __init__(self, chapters: bool):
        self.chapters = chapters
        self.chap = 0
        self.sec = [0, 0, 0]          # section, subsection, subsubsection
        self.appendix = False
        self.table = 0
        self.within: str | None = "chapter" if chapters else None
        self.template: str | None = None
        self.unsure = False

    def the(self, level: str) -> str:
        if level == "chapter":
            return _alph(self.chap) if (self.appendix and self.chapters) else str(self.chap)
        s = self.sec[0]
        sec = _alph(s) if (self.appendix and not self.chapters) else str(s)
        if self.chapters:
            sec = f"{self.the('chapter')}.{s}"
        if level == "section":
            return sec
        if level == "subsection":
            return f"{sec}.{self.sec[1]}"
        return f"{sec}.{self.sec[1]}.{self.sec[2]}"

    def current_ref(self) -> str:
        if self.sec[2]:
            return self.the("subsubsection")
        if self.sec[1]:
            return self.the("subsection")
        if self.sec[0]:
            return self.the("section")
        if self.chapters and self.chap:
            return self.the("chapter")
        return "?"

    def table_number(self) -> str | None:
        if self.unsure:
            return None
        n = self.table
        if self.template is not None:
            t = self.template
            subs = {
                r"\\arabic\s*\{table\}": str(n), r"\\roman\s*\{table\}": _roman(n).lower(),
                r"\\Roman\s*\{table\}": _roman(n), r"\\alph\s*\{table\}": _alph(n).lower(),
                r"\\Alph\s*\{table\}": _alph(n), r"\\thesection(?![A-Za-z])": self.the("section"),
                r"\\arabic\s*\{section\}": str(self.sec[0]), r"\\Alph\s*\{section\}": _alph(self.sec[0]),
                r"\\thechapter(?![A-Za-z])": self.the("chapter"), r"\\arabic\s*\{chapter\}": str(self.chap),
                r"\\thesubsection(?![A-Za-z])": self.the("subsection"),
            }
            for pat, val in subs.items():
                t = re.sub(pat, lambda _m, v=val: v, t)
            t = t.replace("{", "").replace("}", "").strip()
            if "\\" in t or "#" in t or not t:
                return None
            return t
        if self.within in ("section", "subsection", "chapter"):
            return f"{self.the(self.within)}.{n}"
        return str(n)


_EVENTS = re.compile(
    r"\\(?P<sec>chapter|section|subsection|subsubsection)(?P<star>\*?)\s*(?=[\[{])"
    r"|\\(?P<app>appendix)(?![A-Za-z@])"
    r"|\\begin\s*\{(?P<appenv>appendices|subappendices)\}"
    r"|\\(?P<within>numberwithin|counterwithin)(?P<wstar>\*?)\s*\{table\}\s*\{(?P<wtarget>[A-Za-z]+)\}"
    r"|\\(?P<without>counterwithout)\*?\s*\{table\}\s*\{[A-Za-z]+\}"
    r"|\\@addtoreset\s*\{table\}\s*\{(?P<reset>[A-Za-z]+)\}"
    r"|\\(?P<setc>setcounter|addtocounter)\s*\{(?P<ctr>table|section|chapter)\}\s*\{(?P<cval>[^{}]*)\}"
    r"|\\(?:renewcommand|def)\s*\{?\s*\\thetable\s*\}?\s*(?=\{)(?P<thetable>)"
    r"|\\label\s*\{(?P<label>[^{}]*)\}"
    r"|\\captionof\s*\{table\*?\}(?P<capof>)")


# ---------------------------------------------------------------------------------------------
# Drafts

def _comment_runs(lines: list[str]) -> list[tuple[int, int]]:
    """Runs of whole-line comments (blank lines allowed inside), as [first, last) line indices."""
    runs = []
    i, n = 0, len(lines)
    while i < n:
        if lines[i].lstrip().startswith("%"):
            j = i
            last = i
            while j < n and (lines[j].lstrip().startswith("%") or not lines[j].strip()):
                if lines[j].strip():
                    last = j
                j += 1
            runs.append((i, last + 1))
            i = last + 1
        else:
            i += 1
    return runs


def _uncomment(line: str, levels: int) -> str | None:
    """Remove `levels` leading comment marks from a line; None if it has fewer."""
    rest = line
    for _ in range(levels):
        m = re.match(r"\s*%", rest)
        if not m:
            return None if rest.strip() else ""
        rest = rest[m.end():]
    return rest


def _float_spans(text: str, envs: list[_Env]) -> list[int]:
    """Indices of top-level float environments (not nested inside another float)."""
    out = []
    for i, e in enumerate(envs):
        if e.name in FLOAT_ENVS and not any(envs[a].name in FLOAT_ENVS for a in _ancestors(envs, i)):
            out.append(i)
    return out


# ---------------------------------------------------------------------------------------------
# Links

_GH = re.compile(r"github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9_.-]+)", re.I)
_GH_SKIP = {"orgs", "features", "topics", "sponsors", "about", "site", "settings", "marketplace",
            "pricing", "login", "search", "collections", "explore", "issues", "pulls", "apps", "notifications",
            "enterprise", "readme", "security", "trending"}
_HF = re.compile(r"(?:huggingface\.co|hf\.co)/((?:datasets|spaces)/)?([A-Za-z0-9][\w.-]*)(?:/([A-Za-z0-9][\w.-]*))?", re.I)
_HF_SKIP = {"docs", "blog", "papers", "join", "pricing", "models", "transformers", "datasets", "spaces",
            "login", "settings", "learn", "tasks", "course", "chat", "inference-api", "welcome", "new",
            "organizations", "enterprise", "terms-of-service", "privacy", "posts", "collections"}


def _links(text: str) -> tuple[list[str], list[str]]:
    t = text.replace("\\_", "_").replace("\\#", "#").replace("\\%", "%").replace("\\&", "&")
    t = re.sub(r"\\textasciitilde\s*(\{\})?|\\~\{\}", "~", t)
    repos: list[str] = []
    seen: set[str] = set()
    for m in _GH.finditer(t):
        owner, repo = m.group(1), m.group(2)
        repo = re.sub(r"\.git$", "", repo.rstrip("."))
        repo = re.sub(r"\.git$", "", repo)
        if owner.lower() in _GH_SKIP or not repo or repo in (".", ".."):
            continue
        url = f"https://github.com/{owner}/{repo}"
        if url.lower() not in seen:
            seen.add(url.lower())
            repos.append(url)
    hfs: list[str] = []
    seen = set()
    for m in _HF.finditer(t):
        kind, org, name = m.group(1) or "", m.group(2), m.group(3)
        org = org.rstrip(".")
        if not kind and org.lower() in _HF_SKIP:
            continue
        if name:
            name = name.rstrip(".")
            if name in ("tree", "blob", "resolve", "discussions", "commits", "raw"):
                name = None
        url = f"https://huggingface.co/{kind}{org}" + (f"/{name}" if name else "")
        if url.lower() not in seen:
            seen.add(url.lower())
            hfs.append(url)
    return repos, hfs


# ---------------------------------------------------------------------------------------------
# The whole document

def _parse(root: Path, version: str, out: ParsedSource) -> None:
    notes = out.notes
    if not root.exists():
        notes.append(f"source folder not found: {root}")
        return
    if root.is_file():
        root_dir, main = root.parent, root
    else:
        root_dir = root
        main = _find_main(root, notes)
    if main is None:
        notes.append("no .tex files in the source")
        return
    root_dir = root_dir.resolve()
    main = main.resolve()
    out.main_file = main.relative_to(root_dir).as_posix() if root_dir in main.parents else main.name

    doc = _Doc()
    _flatten(root_dir, main, doc, (main,), notes)
    out.files = sorted({f for f in doc.files})
    lines = doc.lines
    raw = "\n".join(lines)
    starts = []
    pos = 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1

    def file_at(offset: int) -> str:
        k = bisect_right(starts, offset) - 1
        return doc.files[k] if 0 <= k < len(doc.files) else out.main_file or ""

    # printed text: comments blanked, offsets kept
    printed_lines = []
    for ln in lines:
        c = _comment_start(ln)
        printed_lines.append(ln if c < 0 else ln[:c] + " " * (len(ln) - c))
    printed = "\n".join(printed_lines)

    bd0 = re.search(r"\\begin\s*\{document\}", printed)
    body_start_raw = bd0.end() if bd0 else 0

    # dead regions: \iffalse ... \fi, comment environments, after \end{document}
    dead: list[tuple[int, int]] = []
    excl = {"comment"} | set(re.findall(r"\\excludecomment\s*\{([^{}]+)\}", printed))
    for name in excl:
        for m in re.finditer(r"\\begin\s*\{" + re.escape(name) + r"\}", printed):
            e = re.compile(r"\\end\s*\{" + re.escape(name) + r"\}").search(printed, m.end())
            end = e.end() if e else len(printed)
            dead.append((m.start(), end))
    tok = re.compile(r"\\(if[A-Za-z@]*|fi)(?![A-Za-z@])")
    for m in re.finditer(r"\\iffalse(?![A-Za-z@])", printed):
        if any(a <= m.start() < b for a, b in dead):
            continue
        if re.search(r"\\(let|def|newcommand|renewcommand)\s*\{?\s*\\[A-Za-z@]+\s*\}?\s*=?\s*\{?\s*$",
                     printed[max(0, m.start() - 80):m.start()]) or m.start() < body_start_raw:
            continue           # \let\ifanon\iffalse defines a switch; it hides nothing
        depth, end = 1, None
        for t in tok.finditer(printed, m.end()):
            name = t.group(1)
            if name == "fi":
                depth -= 1
                if depth == 0:
                    end = t.end()
                    break
            elif name not in ("ifthenelse", "iftoggle"):
                depth += 1
        if end is None:
            f = re.compile(r"\\fi(?![A-Za-z@])").search(printed, m.end())
            end = f.end() if f else len(printed)
        dead.append((m.start(), end))
    ed = re.search(r"\\end\s*\{document\}", printed)
    if ed:
        dead.append((ed.end(), len(printed)))
    if dead:
        chars = list(printed)
        for a, b in dead:
            for k in range(a, b):
                if chars[k] != "\n":
                    chars[k] = " "
        printed = "".join(chars)

    bd = re.search(r"\\begin\s*\{document\}", printed)
    body_start = bd.end() if bd else 0
    chapters = bool(re.search(r"\\documentclass\s*(\[[^\]]*\])?\s*\{(report|book|memoir|scrreprt|scrbook|thesis)\}", printed[:body_start or len(printed)]))

    macros = _collect_macros(printed)
    envs = _envs(printed)
    float_idx = [i for i in _float_spans(printed, envs) if envs[i].start >= body_start]
    float_set = set(float_idx)

    # \captionof{table} outside floats makes its enclosing environment a table
    extra_floats: list[int] = []
    for m in re.finditer(r"\\captionof\s*\{table\*?\}", printed):
        if m.start() < body_start:
            continue
        if any(envs[i].start <= m.start() < envs[i].end for i in float_idx):
            continue
        enclosing = [i for i, e in enumerate(envs) if e.start < m.start() < e.end and e.name != "document"]
        if enclosing:
            inner = max(enclosing, key=lambda i: envs[i].start)
            # widen to the outermost environment that is not the document, if it holds a tabular
            outer = min(enclosing, key=lambda i: envs[i].start)
            pick = inner
            if not any(envs[j].name in TABULAR_ENVS and envs[inner].start <= envs[j].start < envs[inner].end
                       for j in range(len(envs))):
                pick = outer
            if pick not in float_set and pick not in extra_floats:
                extra_floats.append(pick)
    all_floats = sorted(float_idx + extra_floats, key=lambda i: envs[i].start)
    # drop floats nested inside another chosen one
    chosen: list[int] = []
    for i in all_floats:
        if not any(envs[j].start < envs[i].start < envs[j].end for j in chosen):
            chosen.append(i)

    # display numbers and labels, by walking the document in order
    ctr = _Counters(chapters)
    refs: dict[str, str] = {}
    events = []
    for m in _EVENTS.finditer(printed):
        events.append((m.start(), "ev", m))
    for i in chosen:
        events.append((envs[i].start, "float", i))
    events.sort(key=lambda t: (t[0], 0 if t[1] == "float" else 1))
    numbers_for: dict[int, list[str | None]] = {}
    float_ranges = [(envs[i].start, envs[i].end, i) for i in chosen]
    for offset, kind, obj in events:
        if kind == "float":
            e = envs[obj]
            body = printed[e.inner:e.inner_end]
            count = _float_number_count(body) if e.name not in SELF_TABULAR else (
                1 if re.search(r"\\caption(?![A-Za-z@*])", body) else 0)
            if e.name not in FLOAT_ENVS:      # an environment made a table by \captionof
                count = sum(1 for c in _captions_in(body) if c[3])
            nums = []
            for _ in range(count):
                ctr.table += 1
                nums.append(ctr.table_number())
            numbers_for[obj] = nums
            for lm in re.finditer(r"\\label\s*\{([^{}]*)\}", body):
                if nums:
                    refs.setdefault(lm.group(1).strip(), nums[0] or "?")
            continue
        m = obj
        inside_float = any(a <= offset < b for a, b, _ in float_ranges)
        if m.group("sec"):
            if offset < body_start or m.group("star"):
                continue
            level = m.group("sec")
            if level == "chapter":
                ctr.chap += 1
                ctr.sec = [0, 0, 0]
                if ctr.within == "chapter":
                    ctr.table = 0
            elif level == "section":
                ctr.sec = [ctr.sec[0] + 1, 0, 0]
                if ctr.within == "section":
                    ctr.table = 0
            elif level == "subsection":
                ctr.sec[1] += 1
                ctr.sec[2] = 0
                if ctr.within == "subsection":
                    ctr.table = 0
            else:
                ctr.sec[2] += 1
        elif m.group("app") or m.group("appenv"):
            if offset < body_start:
                continue
            if not ctr.appendix:
                ctr.appendix = True
                if chapters:
                    ctr.chap = 0
                else:
                    ctr.sec = [0, 0, 0]
        elif m.group("within"):
            target = m.group("wtarget")
            ctr.within = None if m.group("wstar") else target
            if m.group("wstar"):
                ctr.template = ctr.template
        elif m.group("without"):
            ctr.within = None
        elif m.group("reset"):
            pass   # resets without changing how the number prints; rare enough to ignore
        elif m.group("setc"):
            try:
                val = int(m.group("cval").strip())
            except ValueError:
                if m.group("ctr") == "table":
                    ctr.unsure = True
                continue
            target = m.group("ctr")
            add = m.group("setc") == "addtocounter"
            if target == "table":
                ctr.table = ctr.table + val if add else val
            elif target == "section":
                ctr.sec[0] = ctr.sec[0] + val if add else val
            else:
                ctr.chap = ctr.chap + val if add else val
        elif m.group("thetable") is not None:
            r = _read_brace(printed, m.end())
            if r:
                ctr.template = r[0]
        elif m.group("label"):
            if offset >= body_start and not inside_float:
                refs.setdefault(m.group("label").strip(), ctr.current_ref())
        elif m.group("capof") is not None:
            pass   # counted with its float above

    out_tables: list[ParsedTable] = []
    per_file: dict[str, int] = {}
    for i in chosen:
        e = envs[i]
        f = file_at(e.start)
        per_file[f] = per_file.get(f, 0) + 1
        fl = _Float(env=e.name, offset=e.start, body=printed[e.inner:e.inner_end], file=f,
                    commented=False, numbers=numbers_for.get(i, []))
        try:
            out_tables += _parse_float(fl, version, macros, refs, per_file[f])
        except Exception as ex:
            log.exception("float parse failed")
            notes.append(f"table at {f} could not be parsed: {type(ex).__name__}: {ex}")

    # ---- drafts
    drafts: list[_Float] = []
    printed_float_ranges = [(envs[i].start, envs[i].end, envs[i]) for i in chosen]

    def add_drafts_from(text: str, base: int, file_for, context=None) -> None:
        de = _envs(text)
        fl_idx = _float_spans(text, de)
        for i in fl_idx:
            e = de[i]
            drafts.append(_Float(env=e.name, offset=base + e.start, body=text[e.inner:e.inner_end],
                                 file=file_for(base + e.start), commented=True))
        # a commented-out tabular inside a printed table: an earlier version of that table
        for i, e in enumerate(de):
            if e.name not in TABULAR_ENVS or e.name in SELF_TABULAR:
                continue
            if any(de[a].name in FLOAT_ENVS or de[a].name in TABULAR_ENVS for a in _ancestors(de, i)):
                continue
            line_start = text.rfind("\n", 0, e.start) + 1
            if text[line_start:e.start].strip():
                continue          # "& \begin{tabular}{@{}c@{}}..." is a commented-out cell, not a table
            host = next((h for a, b, h in printed_float_ranges if a <= base + e.start < b), None)
            if host is None:
                continue
            hb = printed[host.inner:host.inner_end]
            caps = [c for c in _captions_in(hb) if c[4] == "caption"]
            lab = re.search(r"\\label\s*\{([^{}]*)\}", hb)
            drafts.append(_Float(env="table" if host.name in SELF_TABULAR else host.name,
                                 offset=base + e.start, body=text[e.start:e.end],
                                 file=file_for(base + e.start), commented=True,
                                 context_caption=caps[0][2] if caps else None,
                                 context_label=lab.group(1).strip() if lab else None))

    # 1. runs of commented-out lines
    for a, b in _comment_runs(lines):
        block = lines[a:b]
        if not any(re.search(r"\\begin\s*\{(" + "|".join(map(re.escape, FLOAT_ENVS | TABULAR_ENVS)) + r")\}", ln)
                   for ln in block):
            continue
        levels = set()
        for ln in block:
            if re.search(r"\\begin\s*\{", ln):
                lv = len(re.match(r"(\s*%)*", ln).group(0).replace(" ", "").replace("\t", ""))
                levels.add(max(1, lv))
        seen_spans: list[tuple[int, int]] = []
        for lv in sorted(levels):
            un = []
            for ln in block:
                u = _uncomment(ln, lv)
                if u is None:
                    u = ""
                c = _comment_start(u)
                u = u if c < 0 else u[:c]
                # keep offsets roughly aligned to the original line
                un.append(u + " " * max(0, len(ln) - len(u)))
            text = "\n".join(un)
            before = len(drafts)
            add_drafts_from(text, starts[a], file_at)
            # drop drafts found again at a deeper level
            new = drafts[before:]
            kept = []
            for d in new:
                if any(s <= d.offset < e for s, e in seen_spans):
                    continue
                kept.append(d)
            del drafts[before:]
            drafts.extend(kept)
            for d in kept:
                seen_spans.append((d.offset, d.offset + len(d.body) + 20))
    # 2. dead regions
    for a, b in dead:
        seg = _strip_comments(raw[a:b])
        add_drafts_from(seg, a, file_at)
    # 3. files whose \input is commented out
    for line_idx, target in doc.commented_inputs:
        if target in doc.live:
            continue
        sub = _Doc()
        _flatten(root_dir, target, sub, (target,), [])
        text = "\n".join(sub.lines)
        try:
            rel = target.relative_to(root_dir).as_posix()
        except ValueError:
            rel = target.name
        add_drafts_from(_strip_comments(text), starts[line_idx], lambda _o, r=rel: r)
        doc.live.add(target)

    # de-duplicate drafts (a run inside a dead region is found twice)
    uniq: dict[tuple[str, str], _Float] = {}
    for d in drafts:
        k = (d.file, re.sub(r"\s+", "", _strip_comments(d.body)))
        if k not in uniq:
            uniq[k] = d
    per_file_d: dict[str, int] = {}
    for d in sorted(uniq.values(), key=lambda d: d.offset):
        per_file_d[d.file] = per_file_d.get(d.file, 0) + 1
        try:
            ts = _parse_float(d, version, macros, refs, per_file_d[d.file])
        except Exception as ex:
            log.exception("draft parse failed")
            notes.append(f"draft at {d.file} could not be parsed: {type(ex).__name__}: {ex}")
            continue
        for t in ts:
            t.key = f"draft:{t.key}"
            t.number = None
        # a draft only matters for its numbers
        out_tables += [t for t in ts if any(c.value is not None for c in t.cells)]

    # keys unique within the version; positions as order of appearance
    out_tables.sort(key=lambda t: (t.position, t.commented))
    seen_keys: dict[str, int] = {}
    for idx, t in enumerate(out_tables):
        if t.key in seen_keys:
            seen_keys[t.key] += 1
            t.key = f"{t.key}~{seen_keys[t.key]}"
        else:
            seen_keys[t.key] = 1
        t.position = idx
    if out_tables and notes:
        out_tables[0].notes = [f"document: {n}" for n in notes] + out_tables[0].notes
    out.tables = out_tables

    # abstract
    abstract = ""
    am = re.search(r"\\begin\s*\{abstract\}(.*?)\\end\s*\{abstract\}", printed, re.S)
    if am:
        abstract = am.group(1)
    else:
        m = re.search(r"\\abstract\s*(?=\{)", printed)
        if m:
            r = _read_brace(printed, m.end())
            if r:
                abstract = r[0]
    if abstract:
        abstract = _expand_macros(abstract, macros)
        out.abstract = clean(abstract, refs)
    out.repo_urls, out.hf_urls = _links(printed)
