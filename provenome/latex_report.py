"""Debugging report: what the LaTeX parser and the matcher find in one paper.

    python -m provenome.latex_report 2306.15794
    python -m provenome.latex_report 2306.15794 --changed      # only numbers that moved
    python -m provenome.latex_report 2306.15794 --no-cells     # tables without their cells

Prints, per version, each table found (number, key, caption, header, rows, cells), then the
matched numbers with their value in each version and any drafts. Uses the source cache in
.cache/; when arXiv cannot be reached it falls back to the versions already cached.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .align import changed, draft_differs, match_tables
from .latex import parse_source_full
from .models import Cell, ParsedTable

ROOT = Path(__file__).resolve().parent.parent


def _versions(arxiv_id: str, cache: Path, offline: bool) -> list[str]:
    if not offline:
        try:
            from .sources.arxiv import fetch_record
            return [v.name for v in fetch_record(arxiv_id).versions]
        except Exception as e:  # network down, arXiv busy: use what is cached
            print(f"(arXiv record not available: {e}; using cached versions)", file=sys.stderr)
    rec = cache / "arxiv" / arxiv_id / "record.json"
    if rec.is_file():
        try:
            return [v[0] for v in json.loads(rec.read_text())["versions"]]
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    d = cache / "arxiv" / arxiv_id
    names = [p.name for p in d.iterdir() if p.is_dir() and re.fullmatch(r"v\d+", p.name)] if d.is_dir() else []
    return sorted(names, key=lambda v: int(v[1:]))


def _source(arxiv_id: str, version: str, cache: Path, offline: bool) -> tuple[str, Path | None]:
    dest = cache / "arxiv" / arxiv_id / version
    if (dest / ".kind").exists() or not offline:
        from .sources.arxiv import fetch_source
        return fetch_source(arxiv_id, version, cache)
    return "none", None


def _short(text: str, n: int = 140) -> str:
    text = text or ""
    return text if len(text) <= n else text[: n - 1] + "…"


def _cell(c: Cell) -> str:
    flags = ("*" if c.bold else "") + ("_" if c.underline else "")
    extra = ""
    if c.margin is not None:
        extra += f" m={c.margin:+g}"
    if c.pm is not None:
        extra += f" ±{c.pm:g}"
    return f"{c.text}{flags}{extra}"


def print_table(t: ParsedTable, cells: bool = True) -> None:
    tag = "DRAFT " if t.commented else ""
    print(f"  {tag}Table {t.number or '-'}  key={t.key}  env={t.env}  file={t.file}  "
          f"lower_is_better={t.lower_is_better}")
    print(f"    caption: {_short(t.caption, 200)}")
    print(f"    header ({len(t.header)}): {t.header}")
    print(f"    rows ({len(t.rows)}): {t.rows}")
    nums = sum(1 for c in t.cells if c.value is not None)
    print(f"    cells: {len(t.cells)} ({nums} numeric)")
    if cells:
        by_row: dict[str, list[Cell]] = {}
        for c in t.cells:
            by_row.setdefault(c.row, []).append(c)
        for r in t.rows:
            parts = "; ".join(f"{c.column} = {_cell(c)}" for c in by_row.get(r, []))
            print(f"      {r}: {parts}")
    for n in t.notes:
        print(f"    note: {n}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arxiv", help="arXiv id or link")
    ap.add_argument("--cache", default=str(ROOT / ".cache"), help="source cache folder (default: .cache)")
    ap.add_argument("--changed", action="store_true", help="only print numbers that changed, are new, or have drafts")
    ap.add_argument("--no-cells", action="store_true", help="do not print each table's cells")
    ap.add_argument("--offline", action="store_true", help="never touch the network; use the cache only")
    args = ap.parse_args(argv)

    from .sources.arxiv import parse_id
    arxiv_id = parse_id(args.arxiv)
    cache = Path(args.cache)
    versions = _versions(arxiv_id, cache, args.offline)
    if not versions:
        print(f"No versions found for {arxiv_id}.")
        return 1
    print(f"arXiv {arxiv_id}: versions {', '.join(versions)}")

    by_version: dict[str, list[ParsedTable]] = {}
    for v in versions:
        kind, root = _source(arxiv_id, v, cache, args.offline)
        print(f"\n=== {v}: {kind} {root or ''}")
        if kind != "tex" or root is None:
            continue
        res = parse_source_full(root, v)
        by_version[v] = res.tables
        printed = [t for t in res.tables if not t.commented]
        drafts = [t for t in res.tables if t.commented]
        print(f"  main file: {res.main_file}; {len(res.files)} files; "
              f"{len(printed)} printed tables, {len(drafts)} drafts")
        for n in res.notes:
            print(f"  note: {n}")
        print(f"  abstract: {_short(res.abstract, 300)}")
        print(f"  repo links: {res.repo_urls}")
        print(f"  Hugging Face links: {res.hf_urls}")
        for t in res.tables:
            print_table(t, cells=not args.no_cells)

    order = [v for v in versions if v in by_version]
    matched = match_tables(by_version, order)
    print(f"\n=== Matched: {len(matched)} tables")
    total = moved = only = with_draft = 0
    for mt in matched:
        nums = mt.numbers
        ch = [n for n in nums if changed(n)]
        print(f"\n  [{mt.number or '-'}] {mt.key}: printed in {list(mt.versions) or 'none'}, "
              f"drafts in {list(mt.drafts) or 'none'}; {len(nums)} numbers, {len(ch)} changed")
        print(f"    caption: {_short(mt.caption, 160)}")
        for v, cmap in mt.columns.items():
            renamed = {a: b for a, b in cmap.items() if a != b}
            if renamed:
                print(f"    {v} columns renamed: {renamed}")
        for n in nums:
            is_changed = changed(n)
            present = [v for v in order if v in n.values]
            is_partial = len(order) > 1 and 0 < len(present) < len(order)
            has_draft = bool(n.drafts)
            total += 1
            moved += is_changed
            only += is_partial
            with_draft += has_draft
            if args.changed and not (is_changed or is_partial or (has_draft and draft_differs(n))):
                continue
            vals = "  ".join(f"{v}={_cell(c)}" for v, c in n.values.items())
            drafts = "  ".join(f"draft {v}={_cell(c)}" for v, c in n.drafts.items())
            marks = []
            if is_changed:
                marks.append("CHANGED")
            if is_partial:
                marks.append("only in " + ",".join(present) if present else "draft only")
            if has_draft and draft_differs(n):
                marks.append("DRAFT DIFFERS")
            print(f"    {n.row} | {n.column}: {vals}" + (f"  | {drafts}" if drafts else "") +
                  (f"   <{'; '.join(marks)}>" if marks else ""))
    print(f"\n=== Summary: {len(matched)} matched tables, {total} numbers, {moved} changed between versions, "
          f"{only} not in every version, {with_draft} with a draft value")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
