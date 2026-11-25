"""LaTeX table parsing and cross-version matching.

The HyenaDNA tests run on the cached arXiv sources (.cache/arxiv/2306.15794/v1 and v2) and are
skipped when the cache is missing. The rest build small LaTeX sources in a temporary folder.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from provenome.align import changed, match_tables
from provenome.latex import clean, parse_source, parse_source_full
from provenome.models import ParsedTable

ROOT = Path(__file__).resolve().parent.parent
HYENA = ROOT / ".cache" / "arxiv" / "2306.15794"


# ---------------------------------------------------------------------------------------------
# helpers

def _write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


def _doc(body: str, preamble: str = "") -> str:
    return "\\documentclass{article}\n" + preamble + "\n\\begin{document}\n" + body + "\n\\end{document}\n"


def _cell(t: ParsedTable, row: str, col: str):
    hits = [c for c in t.cells if c.row == row and c.column == col]
    assert hits, f"no cell {row!r} / {col!r}; rows {t.rows}, header {t.header}"
    return hits[0]


def _printed(tables: list[ParsedTable]) -> list[ParsedTable]:
    return [t for t in tables if not t.commented]


# ---------------------------------------------------------------------------------------------
# HyenaDNA (2306.15794), v1 and v2

@pytest.fixture(scope="module")
def hyena():
    if not (HYENA / "v1" / "src").is_dir() or not (HYENA / "v2" / "src").is_dir():
        pytest.skip("HyenaDNA sources are not cached")
    out = {}
    for v in ("v1", "v2"):
        out[v] = parse_source(HYENA / v / "src", v)
    return out


@pytest.fixture(scope="module")
def hyena_matched(hyena):
    return match_tables({v: hyena[v][0] for v in ("v1", "v2")}, ["v1", "v2"])


def _by_label(tables, label, commented=False):
    hits = [t for t in tables if t.label == label and t.commented == commented]
    assert len(hits) == 1, [t.key for t in tables]
    return hits[0]


def test_hyena_genomic_benchmarks(hyena):
    v1 = _by_label(hyena["v1"][0], "tab:genomic-benchmark")
    v2 = _by_label(hyena["v2"][0], "tab:genomic-benchmark")
    assert v1.number == "4.1" and v2.number == "4.1"
    assert len(v1.rows) == 8 and len(v2.rows) == 8
    assert v1.header == ["CNN", "Transformer", "HyenaDNA"]
    assert v2.header == ["CNN", "DNABERT", "GPT", "HyenaDNA"]
    c = _cell(v1, "Coding vs Intergenomic", "HyenaDNA")
    assert c.value == 87.6 and c.margin == 3.5
    c = _cell(v2, "Coding vs Intergenomic", "DNABERT")
    assert c.value == 92.5 and c.bold
    assert v1.lower_is_better is False


def test_hyena_draft_in_v2(hyena, hyena_matched):
    draft = _by_label(hyena["v2"][0], "tab:genomic-benchmark", commented=True)
    assert draft.number is None
    c = _cell(draft, "Coding vs Intergenomic", "HyenaDNA")
    assert c.value == 91.1 and c.margin == 3.5
    mt = next(m for m in hyena_matched if m.key == "tab:genomic-benchmark")
    assert mt.drafts.get("v2") is draft
    n = next(n for n in mt.numbers if n.row == "Coding vs Intergenomic" and n.column == "HyenaDNA")
    assert n.drafts["v2"].value == 91.1
    assert n.values["v1"].value == 87.6 and n.values["v2"].value == 91.3


def test_hyena_nucleotide_transformer(hyena):
    v1 = _by_label(hyena["v1"][0], "tab:nuctran")
    v2 = _by_label(hyena["v2"][0], "tab:nuctran")
    assert v1.number == "4.2" and v2.number == "4.2"
    assert len(v1.rows) == 17 and len(v2.rows) == 18
    assert "Splice all" in v2.rows and "Splice all" not in v1.rows
    assert "NT / 500M / 1" in v1.header and "HyenaDNA / 1.6M / 1" in v1.header
    assert _cell(v1, "H3", "HyenaDNA / 1.6M / 1").value == 82.3
    assert _cell(v2, "H3", "HyenaDNA / 1.6M / 1").value == 81.7


def test_hyena_matching(hyena_matched):
    gb = next(m for m in hyena_matched if m.key == "tab:genomic-benchmark")
    nt = next(m for m in hyena_matched if m.key == "tab:nuctran")
    assert gb.number == "4.1" and nt.number == "4.2"
    assert gb.columns["v1"]["Transformer"] == "GPT"
    assert gb.columns["v2"]["GPT"] == "GPT"
    hy_gb = [n for n in gb.numbers if n.column == "HyenaDNA"]
    hy_nt = [n for n in nt.numbers if n.column == "HyenaDNA / 1.6M / 1"]
    assert len(hy_gb) == 8 and len(hy_nt) == 18
    assert sum(changed(n) for n in hy_gb) == 4
    assert sum(changed(n) for n in hy_nt) == 14
    only_v2 = [n for n in hy_gb + hy_nt if list(n.values) == ["v2"]]
    assert [n.row for n in only_v2] == ["Splice all"]
    gpt = [n for n in gb.numbers if n.column == "GPT"]
    assert len(gpt) == 8 and all(set(n.values) == {"v1", "v2"} for n in gpt)
    assert gb.numbers[0].id.startswith("tab:genomic-benchmark|")
    ids = [n.id for m in hyena_matched for n in m.numbers]
    assert len(ids) == len(set(ids))


def test_hyena_abstract_and_links(hyena):
    assert "12 of 17" in hyena["v1"][1]
    assert "12 of 18" in hyena["v2"][1]
    assert "\\" not in hyena["v2"][1]
    assert "https://github.com/HazyResearch/hyena-dna" in hyena["v2"][2]


# ---------------------------------------------------------------------------------------------
# Synthetic sources

def test_flatten_inputs_missing_file_and_numbering(tmp_path):
    _write(tmp_path, {
        "main.tex": _doc(
            "\\section{Intro}\n\\input{sec/results}\n\\input{missing}\n\\appendix\n\\section{More}\n"
            "\\include{sec/app.tex}\n",
            preamble="\\usepackage{chngcntr}\n\\counterwithin{table}{section}"),
        "sec/results.tex": "\\section{Results}\n\\begin{table}\\caption{Main}\\label{tab:a}\n"
                           "\\begin{tabular}{lc}\\toprule Model & Acc \\\\ \\midrule A & 1.0 \\\\ \\bottomrule\\end{tabular}\\end{table}\n"
                           "\\begin{table*}\\caption{Second}\n"
                           "\\begin{tabular}{lc}\\hline Model & Acc \\\\ \\hline A & 2.0 \\\\ \\hline\\end{tabular}\\end{table*}\n",
        "sec/app.tex": "\\begin{table}\\caption{Appendix one}\\begin{tabular}{lc} Model & Acc \\\\ \\hline B & 3 \\\\\\end{tabular}\\end{table}",
        "other.tex": "\\documentclass{article}\\begin{document}\\end{document}",
    })
    res = parse_source_full(tmp_path, "v1")
    nums = [(t.caption, t.number) for t in res.tables]
    assert nums == [("Main", "2.1"), ("Second", "2.2"), ("Appendix one", "A.1")]
    assert any("missing" in n for n in res.notes)
    assert res.tables[0].file == "sec/results.tex"
    assert res.tables[0].key == "tab:a"


def test_sequential_numbers_and_starred_section(tmp_path):
    body = "\\section*{Intro}\n" + "".join(
        f"\\begin{{table}}\\caption{{T{i}}}\\begin{{tabular}}{{lc}} M & x \\\\ \\midrule a & {i} \\\\ \\end{{tabular}}\\end{{table}}\n"
        for i in range(3)) + "\\begin{table}\\begin{tabular}{lc} M & x \\\\ \\midrule a & 9 \\\\ \\end{tabular}\\end{table}\n"
    _write(tmp_path, {"paper.tex": _doc(body)})
    tables = parse_source(tmp_path, "v1")[0]
    assert [t.number for t in tables] == ["1", "2", "3", None]


def test_multicolumn_multirow_headers_and_labels(tmp_path):
    tab = r"""
\begin{table}[t]
\caption{Results (higher is better).}\label{tab:res}
\begin{tabular}{llcccc}
\toprule
\multirow{2}{*}{Data} & \multirow{2}{*}{Model} & \multicolumn{2}{c}{GB} & \multicolumn{2}{c}{NT} \\
\cmidrule(lr){3-4} \cmidrule(lr){5-6}
 & & Acc & F1 & Acc & F1 \\
\midrule
\multirow{2}{*}{Human} & CNN & 70.1 & \underline{60.2} & 50.0 & 40.0 \\
 & Ours & \textbf{75.3} & $\mathbf{65.0}$ & 55.5$\pm$0.2 & $41.0_{\pm 0.3}$ \\
\midrule
\multicolumn{6}{l}{\textit{Mouse}} \\
Mouse & CNN & 68.0 & -- & \cellcolor{gray}{49.0} & $-1.5$ \\
\bottomrule
\end{tabular}
\end{table}"""
    _write(tmp_path, {"main.tex": _doc(tab)})
    t = parse_source(tmp_path, "v1")[0][0]
    assert t.header == ["GB / Acc", "GB / F1", "NT / Acc", "NT / F1"]
    assert t.rows == ["Human / CNN", "Human / Ours", "Mouse / CNN"]
    assert _cell(t, "Human / Ours", "GB / Acc").bold
    assert _cell(t, "Human / Ours", "GB / F1").bold
    assert _cell(t, "Human / CNN", "GB / F1").underline
    c = _cell(t, "Human / Ours", "NT / Acc")
    assert c.value == 55.5 and c.pm == 0.2
    c = _cell(t, "Human / Ours", "NT / F1")
    assert c.value == 41.0 and c.pm == 0.3
    assert _cell(t, "Mouse / CNN", "GB / F1").value is None
    assert _cell(t, "Mouse / CNN", "NT / Acc").value == 49.0
    assert _cell(t, "Mouse / CNN", "NT / F1").value == -1.5
    assert t.lower_is_better is False


def test_comments_escaped_percent_and_iffalse_drafts(tmp_path):
    body = r"""
\begin{table}\caption{Scores in \% (lower is better)}\label{tab:s}
\begin{tabular}{lc}
Method & Error \\ \hline
A & 5.0\% % 6.0 was the old value
\\
B % & 7.0
& 8.0 \\
\end{tabular}\end{table}
% \begin{table}\caption{Old scores}\label{tab:s}
% \begin{tabular}{lc}
% Method & Error \\ \hline
% A & 4.0 \\
% \end{tabular}\end{table}
\iffalse
\begin{table}\caption{Hidden}\begin{tabular}{lc} M & E \\ \hline A & 1.0 \\ \end{tabular}\end{table}
\fi
"""
    _write(tmp_path, {"main.tex": _doc(body) + "\n\\begin{table}\\caption{After end}\\begin{tabular}{lc} M & E \\\\ \\hline A & 2 \\\\\\end{tabular}\\end{table}"})
    tables = parse_source(tmp_path, "v1")[0]
    printed = _printed(tables)
    assert len(printed) == 1 and printed[0].number == "1"
    t = printed[0]
    assert t.caption == "Scores in % (lower is better)"
    assert t.lower_is_better is True
    assert _cell(t, "A", "Error").value == 5.0
    assert _cell(t, "B", "Error").value == 8.0
    drafts = [d for d in tables if d.commented]
    assert sorted(d.caption for d in drafts) == ["After end", "Hidden", "Old scores"]
    assert all(d.number is None for d in drafts)
    old = next(d for d in drafts if d.caption == "Old scores")
    assert _cell(old, "A", "Error").value == 4.0 and old.label == "tab:s"

    matched = match_tables({"v1": tables}, ["v1"])
    mt = next(m for m in matched if m.key == "tab:s")
    assert mt.drafts["v1"] is old
    n = next(n for n in mt.numbers if n.row == "A")
    assert n.values["v1"].value == 5.0 and n.drafts["v1"].value == 4.0


def test_commented_input_file_is_a_draft(tmp_path):
    _write(tmp_path, {
        "main.tex": _doc("\\input{tabs/new}\n% \\input{tabs/old}\n"),
        "tabs/new.tex": "\\begin{table}\\caption{New}\\begin{tabular}{lc}M & x\\\\\\hline a & 1\\\\\\end{tabular}\\end{table}",
        "tabs/old.tex": "\\begin{table}\\caption{Old}\\begin{tabular}{lc}M & x\\\\\\hline a & 2\\\\\\end{tabular}\\end{table}",
    })
    tables = parse_source(tmp_path, "v1")[0]
    assert [(t.caption, t.commented, t.file) for t in tables] == [
        ("New", False, "tabs/new.tex"), ("Old", True, "tabs/old.tex")]


def test_longtable_and_user_macros(tmp_path):
    pre = r"\newcommand{\best}[1]{\textbf{#1}}" + "\n" + r"\newcommand{\ours}{\textsc{Hyena}}" + "\n" + \
          r"\renewcommand{\thetable}{S\arabic{table}}"
    body = r"""
\begin{longtable}{lcc}
\caption{Long results}\label{tab:long}\\
\toprule
Model & Acc & Loss \\
\midrule
\endfirsthead
Model & Acc & Loss \\
\endhead
\bottomrule
\endfoot
Base & 80.0 & 0.50 \\
\ours & \best{85.0} & 0.40 \\
\end{longtable}"""
    _write(tmp_path, {"main.tex": _doc(body, pre)})
    t = parse_source(tmp_path, "v1")[0][0]
    assert t.number == "S1" and t.label == "tab:long" and t.caption == "Long results"
    assert t.header == ["Acc", "Loss"]
    assert t.rows == ["Base", "Hyena"]
    assert _cell(t, "Hyena", "Acc").bold and _cell(t, "Hyena", "Acc").value == 85.0


def test_two_tabulars_in_one_float_and_subtables(tmp_path):
    body = r"""
\begin{table}
\caption{Pair}\label{tab:pair}
\begin{subtable}{0.5\linewidth}\caption{Left}\begin{tabular}{lc} M & a \\ \hline x & 1 \\ \end{tabular}\end{subtable}
\begin{subtable}{0.5\linewidth}\caption{Right}\begin{tabular}{lc} M & b \\ \hline x & 2 \\ \end{tabular}\end{subtable}
\end{table}"""
    _write(tmp_path, {"main.tex": _doc(body)})
    tables = parse_source(tmp_path, "v1")[0]
    assert [t.key for t in tables] == ["tab:pair#1", "tab:pair#2"]
    assert [t.caption for t in tables] == ["Pair (Left)", "Pair (Right)"]
    assert [t.number for t in tables] == ["1", "1"]


def test_clean_cells():
    assert clean(r"\textbf{92.5 }") == "92.5"
    assert clean(r"{$\sf HyenaDNA$}") == "HyenaDNA"
    assert clean(r"$6\times10^{-4}$") == "6e-4"
    assert clean(r"71.3$^{\dagger}$") == "71.3"
    assert clean(r"Universit\'e") == "Université"
    assert clean(r"\multicolumn{2}{c}{AdamW}") == "AdamW"
    assert clean(r"\href{https://x.org}{code}") == "code"
    assert clean(r"$\beta_1$, $\beta_2$ = 0.9") == "β1, β2 = 0.9"


def test_odd_input_never_raises(tmp_path):
    _write(tmp_path, {"main.tex": "\\documentclass{article}\\begin{document}\\begin{table}\\begin{tabular}{l"
                                  "\\multicolumn{3}{ & & \\\\ \\end{table} \\input{main} {{{ %"})
    res = parse_source_full(tmp_path, "v1")
    assert isinstance(res.tables, list)
    # an environment that is never closed must not confuse the nesting of the ones after it
    _write(tmp_path / "open", {"main.tex": _doc(
        "\\begin{table}\\begin{minipage}{0.5\\linewidth}\\begin{tabular}{lc} M & x \\\\ \\hline a & 1 \\\\ \\end{table}\n"
        "\\begin{table}\\caption{Next}\\begin{tabular}{lc} M & x \\\\ \\hline b & 2 \\\\ \\end{tabular}\\end{table}\n"
        "\\begin{center}\\begin{itemize}")})
    res = parse_source_full(tmp_path / "open", "v1")
    assert any(t.caption == "Next" for t in res.tables)
    assert parse_source(tmp_path / "nothing-here", "v1") == ([], "", [], [])
    empty = tmp_path / "empty"
    empty.mkdir()
    assert parse_source(empty, "v1") == ([], "", [], [])


# ---------------------------------------------------------------------------------------------
# Matching

def _table(version, label, caption, header, rows, values, commented=False, position=0) -> ParsedTable:
    from provenome.models import Cell
    cells = []
    for r, vals in zip(rows, values):
        for h, v in zip(header, vals):
            if v is None:
                continue
            cells.append(Cell(row=r, column=h, raw=str(v), text=str(v), value=v))
    return ParsedTable(version=version, key=label or f"main.tex#{position}", label=label, number=None,
                       caption=caption, file="main.tex", env="table", commented=commented,
                       header=header, rows=rows, cells=cells, position=position)


def test_match_by_caption_renamed_rows_and_columns():
    v1 = [
        _table("v1", None, "Results on the benchmark suite", ["Transformer", "Ours"],
               ["Task one", "Task two", "Task three"], [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], position=0),
        _table("v1", None, "Ablations of the method", ["A", "B"], ["x", "y"], [[9.0, 8.0], [7.0, 6.0]], position=1),
    ]
    v2 = [
        _table("v2", None, "Ablations of our method", ["A", "B"], ["x", "y"], [[9.0, 8.5], [7.0, 6.0]], position=0),
        _table("v2", None, "Results on the benchmark suite.", ["GPT", "Ours", "New"],
               ["Task one", "Task 2", "Task three"], [[1.0, 2.5, 0.1], [3.0, 4.0, 0.2], [5.0, 6.0, 0.3]], position=1),
    ]
    matched = match_tables({"v1": v1, "v2": v2}, ["v1", "v2"])
    assert len(matched) == 2
    res = next(m for m in matched if m.caption.startswith("Results"))
    assert res.key == "results-on-the-benchmark-suite"
    assert res.columns["v1"] == {"Transformer": "GPT", "Ours": "Ours"}
    task2 = [n for n in res.numbers if n.row == "Task 2"]
    assert {n.column for n in task2} == {"GPT", "Ours", "New"}
    assert all("v1" in n.values for n in task2 if n.column != "New")
    moved = [n for n in res.numbers if changed(n)]
    assert [(n.row, n.column) for n in moved] == [("Task one", "Ours")]
    abl = next(m for m in matched if m.caption.startswith("Ablations"))
    assert [(n.row, n.column) for n in abl.numbers if changed(n)] == [("x", "B")]


def test_unmatched_draft_gets_its_own_table():
    v1 = [_table("v1", "tab:a", "Main", ["Acc"], ["m"], [[1.0]]),
          _table("v1", "tab:z", "Something else entirely", ["Q"], ["zz"], [[42.0]], commented=True, position=1)]
    matched = match_tables({"v1": v1}, ["v1"])
    assert [m.key for m in matched] == ["tab:a", "draft:tab:z"]
    assert matched[1].versions == {} and "v1" in matched[1].drafts
    assert matched[1].numbers[0].drafts["v1"].value == 42.0
