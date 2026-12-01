"""Check a LaTeX draft before posting it: which numbers changed since the last arXiv version, and the six checks.

  .venv/bin/python -m provenome check paper/ --against 2306.15794
  .venv/bin/python -m provenome check paper/                         (no arXiv version yet: the checks only)

For a paper's own authors. The draft folder is read like one more version: every table, printed and commented out,
is matched to the arXiv versions, and the checks Provenome runs on published papers run on the draft (margins that
do not add up, bold that is not the best, abstract claims the tables contradict, one model with two values, hidden
drafts that disagree). The exit code is 1 when a check fails, so it can stop a release script or a CI job.
"""

from __future__ import annotations

from pathlib import Path

from . import checks as checks_mod
from . import claims as claims_mod
from .pipeline import CACHE, method_name
from .sources import arxiv

DRAFT = "draft"


def check(folder: Path, against: str | None = None, cache: Path = CACHE) -> dict:
    from .align import match_tables
    from .latex import parse_source

    draft_tables, abstract, _, _ = parse_source(Path(folder), DRAFT)
    by_version, order, method, comments, title = {}, [], None, "", ""
    if against:
        meta = arxiv.fetch_record(arxiv.parse_id(against))
        title, comments = meta.title, meta.comments
        method = method_name(meta.title, meta.abstract)
        for v in meta.versions:
            kind, root = arxiv.fetch_source(meta.arxiv, v.name, cache)
            if kind == "tex":
                by_version[v.name] = parse_source(root, v.name)[0]
                order.append(v.name)
    if not method and abstract:
        method = method_name("", abstract)
    by_version[DRAFT] = draft_tables
    order.append(DRAFT)
    tables = match_tables(by_version, order)
    claims = claims_mod.extract(DRAFT, abstract, tables) if abstract else []
    found = [c for c in checks_mod.run(tables, claims, method, order, comments) if c["version"] == DRAFT]

    last = order[-2] if len(order) > 1 else None
    changed, new, gone = [], [], []
    for t in tables:
        for n in t.numbers:
            a = n.values.get(last) if last else None
            b = n.values.get(DRAFT)
            row = {"table": t.number or t.key, "row": n.row, "column": n.column}
            if a and b and a.value is not None and b.value is not None and abs(a.value - b.value) > 1e-9:
                changed.append({**row, "was": a.text, "now": b.text})
            elif b and b.value is not None and last and not a:
                new.append({**row, "now": b.text})
            elif a and a.value is not None and not b:
                gone.append({**row, "was": a.text})
    printed = [t for t in draft_tables if not t.commented]
    return {"folder": str(folder), "against": against, "title": title, "versions": order[:-1], "last": last,
            "tables": len(printed), "hidden_tables": len(draft_tables) - len(printed),
            "numbers": sum(1 for t in tables for n in t.numbers if DRAFT in n.values),
            "changed": changed, "new": new, "gone": gone, "checks": found,
            "fails": sum(1 for c in found if c["severity"] == "fail")}


def report(r: dict) -> str:
    lines = [f"Provenome check: {r['folder']}" + (f" against arXiv {r['against']} ({', '.join(r['versions'])})" if r["against"] else "")]
    if r["title"]:
        lines.append(f"  {r['title']}")
    lines.append(f"  {r['numbers']} numbers in {r['tables']} printed tables, {r['hidden_tables']} tables commented out")
    if r["last"]:
        lines.append(f"  {len(r['changed'])} numbers changed since {r['last']}, {len(r['new'])} new, {len(r['gone'])} gone")
        for c in r["changed"][:40]:
            lines.append(f"    Table {c['table']}: {c['row']} · {c['column']}: {c['was']} -> {c['now']}")
        if len(r["changed"]) > 40:
            lines.append(f"    and {len(r['changed']) - 40} more")
    fails = [c for c in r["checks"] if c["severity"] == "fail"]
    warns = [c for c in r["checks"] if c["severity"] == "warn"]
    lines.append(f"  Checks on the draft: {len(fails)} fail, {len(warns)} worth a look")
    for c in fails + warns:
        lines.append(f"    {'FAIL' if c['severity'] == 'fail' else 'LOOK'}  {c['title']}: {c['detail'][:220]}")
    return "\n".join(lines)
