"""Plain data passed between pipeline stages. Nothing here touches the network or the store."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class VersionMeta:
    name: str            # "v1"
    n: int               # 1
    date: str            # ISO 8601, UTC: "2023-06-27T20:46:34Z"
    size: str = ""       # "1792kb", as arXiv reports it
    source_type: str = ""  # arXiv's code: "D" or "" = TeX source, "P" = PDF only, "I" = withdrawn


@dataclass
class PaperMeta:
    arxiv: str           # "2306.15794"
    title: str
    authors: list[str]
    abstract: str        # latest version's abstract, as arXiv serves it
    comments: str        # e.g. "NeurIPS 2023 (Spotlight)"
    categories: list[str]
    versions: list[VersionMeta]
    license: str = ""  # the licence the authors chose on arXiv, as a URL; empty means arXiv's default licence


@dataclass
class Cell:
    row: str                    # row label, cleaned text of the first column(s)
    column: str                 # column header, multi-row headers joined with " / "
    raw: str                    # the cell's LaTeX as written
    text: str                   # cleaned text
    value: float | None         # the first number in the cell, if any
    bold: bool = False          # wrapped in \textbf or \bf
    underline: bool = False     # \underline, often "second best"
    margin: float | None = None  # a printed margin like "(+3.5)" -> 3.5
    pm: float | None = None     # a printed spread like "± 0.2" -> 0.2


@dataclass
class ParsedTable:
    version: str                # "v1"
    key: str                    # stable id within the version: the \label, else "file#index"
    label: str | None
    number: str | None          # display number as printed, e.g. "4.1" or "A.4", when it can be worked out
    caption: str                # cleaned caption text
    file: str                   # path of the .tex file, relative to the source root
    env: str                    # "table", "table*", "wraptable", ...
    commented: bool             # True if the whole table is commented out: a draft, never printed
    header: list[str]           # column headers, after the row-label column(s)
    rows: list[str]             # row labels, in order
    cells: list[Cell]
    lower_is_better: bool | None = None  # from the caption ("lower is better", perplexity, error)
    position: int = 0           # order of appearance in the flattened document
    notes: list[str] = field(default_factory=list)  # parse warnings, kept for the UI


@dataclass
class VersionSource:
    meta: VersionMeta
    kind: str                   # "tex", "pdf" or "none"
    root: Path | None           # unpacked source directory, or the PDF's path
    abstract: str = ""          # cleaned abstract from the LaTeX, when there is one
    tables: list[ParsedTable] = field(default_factory=list)
    repo_urls: list[str] = field(default_factory=list)   # github.com links found in the source
    hf_urls: list[str] = field(default_factory=list)     # huggingface.co links found in the source


@dataclass
class MatchedNumber:
    id: str                     # stable across versions: "<table key>|<row>|<column>"
    table: str                  # MatchedTable.key
    row: str
    column: str
    values: dict[str, Cell] = field(default_factory=dict)   # version name -> printed cell
    drafts: dict[str, Cell] = field(default_factory=dict)   # version name -> commented-out cell


@dataclass
class MatchedTable:
    key: str                    # stable across versions
    number: str | None          # latest display number, e.g. "4.1"
    caption: str                # latest caption
    lower_is_better: bool | None
    versions: dict[str, ParsedTable] = field(default_factory=dict)  # printed table per version
    drafts: dict[str, ParsedTable] = field(default_factory=dict)    # commented-out copy per version
    numbers: list[MatchedNumber] = field(default_factory=list)
    columns: dict[str, dict[str, str]] = field(default_factory=dict)  # version -> {that version's header: stable column name}
