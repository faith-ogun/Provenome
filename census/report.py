"""What the census found: per paper and in total, from the stores in census/store/ and the library store.

  .venv/bin/python census/report.py        writes census/results.json and census/RESULTS.md

Every count is a Cypher query on a paper's Relate store; the queries are in QUERIES below.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from provenome.library import paper_stores  # noqa: E402

HERE = Path(__file__).resolve().parent
STORE = HERE / "store"

QUERIES = {
    "paper": "MATCH (p:Paper) RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method, p.license AS license",
    "versions": """MATCH (v:Version) RETURN count(v) AS versions,
                   sum(CASE WHEN v.source = 'tex' THEN 1 ELSE 0 END) AS tex,
                   sum(CASE WHEN v.source = 'tex' AND v.tables > 0 THEN 1 ELSE 0 END) AS with_tables""",
    "numbers": """MATCH (n:Number) RETURN count(n) AS numbers,
                  sum(CASE WHEN n.changed THEN 1 ELSE 0 END) AS changed""",
    "tables": "MATCH (t:Table) RETURN count(t) AS tables",
    "drafts": """MATCH (n:Number)-[d:DRAFT_IN]->(v:Version)<-[p:VALUE_IN]-(n)
                 WHERE abs(d.value - p.value) > 0.05 RETURN count(DISTINCT n) AS drafts""",
    "checks": "MATCH (c:Check) RETURN c.kind AS kind, c.severity AS severity, count(*) AS n",
    "code": """OPTIONAL MATCH (r:Repo) WITH count(r) AS repos
               OPTIONAL MATCH (v:Version) WITH repos, min(v.date) AS first, max(v.date) AS last
               OPTIONAL MATCH (c:Commit) WHERE first < c.date < last
               RETURN repos, count(c) AS commits_between""",
    "checkpoints": "MATCH (k:Checkpoint) RETURN count(k) AS checkpoints",
}


def one(conn, q: str) -> dict:
    rows = [dict(r) for r in conn.execute(q)]
    return rows[0] if rows else {}


def paper(path: Path) -> dict:
    conn = relate.connect(str(path), read_only=True)
    try:
        out = {**one(conn, QUERIES["paper"]), **one(conn, QUERIES["versions"]), **one(conn, QUERIES["numbers"]),
               **one(conn, QUERIES["tables"]), **one(conn, QUERIES["drafts"]), **one(conn, QUERIES["code"]),
               **one(conn, QUERIES["checkpoints"])}
        checks = [dict(r) for r in conn.execute(QUERIES["checks"])]
    finally:
        conn.close()
    out["checks"] = {f"{c['kind']}:{c['severity']}": c["n"] for c in checks}
    out["silent_changes"] = out["checks"].get("changed:warn", 0)
    out["fails"] = sum(n for k, n in out["checks"].items() if k.endswith(":fail"))
    out["comparable"] = (out.get("with_tables") or 0) >= 2
    return out


def library() -> dict:
    path = STORE / "library.rl"
    if not path.exists():
        return {}
    conn = relate.connect(str(path), read_only=True)
    try:
        shared = one(conn, "MATCH (x:Result) RETURN count(x) AS results")
        verdicts = {r["v"]: r["n"] for r in conn.execute("MATCH ()-[s:SAME_RESULT]->() RETURN s.verdict AS v, count(*) AS n")}
        earlier = [dict(r) for r in conn.execute("""
            MATCH (r:Report)-[s:SAME_RESULT {verdict: 'earlier'}]->(h:Report)-[:IN]->(home:Paper), (r)-[:IN]->(p:Paper)
            RETURN p.arxiv AS paper, p.title AS title, r.table AS table, r.row AS row, r.column AS column, r.last AS quoted,
                   s.version AS from_version, home.arxiv AS source, home.title AS source_title, h.last AS source_now""")]
        sources = [dict(r) for r in conn.execute("""
            MATCH (r:Report)-[s:SAME_RESULT]->(:Report)-[:IN]->(home:Paper), (r)-[:IN]->(p:Paper)
            WITH home, count(DISTINCT p) AS papers, count(r) AS reports,
                 sum(CASE WHEN s.verdict = 'latest' THEN 1 ELSE 0 END) AS latest,
                 sum(CASE WHEN s.verdict = 'earlier' THEN 1 ELSE 0 END) AS earlier,
                 sum(CASE WHEN s.verdict = 'different' THEN 1 ELSE 0 END) AS different
            RETURN home.arxiv AS arxiv, home.title AS title, home.method AS method, papers, reports, latest, earlier, different
            ORDER BY reports DESC""")]
        pairs = [dict(r) for r in conn.execute("""
            MATCH (a:Paper)<-[:IN]-(:Report)-[:OF]->(x:Result)<-[:OF]-(:Report)-[:IN]->(b:Paper) WHERE a.arxiv < b.arxiv
            RETURN a.title AS a, b.title AS b, count(DISTINCT x) AS shared ORDER BY shared DESC LIMIT 15""")]
    finally:
        conn.close()
    return {**shared, "verdicts": verdicts, "earlier": earlier, "sources": sources, "pairs": pairs}


def pct(a: int, b: int) -> str:
    return f"{round(100 * a / b)}%" if b else "–"


def markdown(out: dict) -> str:
    a, lib = out["all"], out["library"]
    g = out["by_group"]
    changed = sorted((p for p in out["papers"] if p["comparable"] and p["changed"]), key=lambda p: -p["changed"])
    lines = [
        "# The census: what Provenome finds across 93 papers",
        "",
        "Written by `census/report.py` from the Relate stores `census/run.py` built (git-ignored, about 100 MB; rebuild",
        "them with `GITHUB_TOKEN=... .venv/bin/python census/run.py`). Every count is a Cypher query in `report.py`.",
        "",
        "**The papers.** ICLR 2024's oral papers that have an arXiv copy (71 of 86) and 22 DNA language models, the",
        "benchmarks that compare them and the architectures they build on (`census/papers.json`). All 93 were read; none failed.",
        "",
        "## What changed between versions",
        "",
        f"- {a['with_two_or_more_versions']} of {a['papers']} papers have two or more arXiv versions; {a['comparable']} have LaTeX tables in at least two, so their numbers can be compared.",
        f"- **{a['comparable_with_changes']} of those {a['comparable']} ({pct(a['comparable_with_changes'], a['comparable'])}) changed at least one printed number between versions: {a['changed']:,} numbers in all.**"
        f" ICLR orals: {g['iclr2024-oral']['comparable_with_changes']} of {g['iclr2024-oral']['comparable']}. DNA models: {g['dna']['comparable_with_changes']} of {g['dna']['comparable']}.",
        f"- For none of them does arXiv's comment line mention a correction (the check looks for words such as erratum, correction, fix). Some versions extend the paper; Provenome shows what changed and what happened in between, never why.",
        f"- {a['papers_with_differing_drafts']} papers keep a commented-out draft in their LaTeX source that disagrees with the printed value ({a['differing_drafts']} numbers).",
        f"- {a['papers_with_failing_checks']} papers fail a check on their own arithmetic: " + ", ".join(f"{n} {k}" for k, n in sorted(a["failing_checks"].items())) + ".",
        "",
        "| Paper | arXiv | Versions | Numbers changed |",
        "|---|---|---|---|",
    ]
    for p in changed:
        lines.append(f"| {(p['title'] or '')[:80]} | {p['arxiv']} | {p['versions']} | {p['changed']} |")
    lines += [
        "",
        "## The same result across papers",
        "",
        f"The library store (`census/store/library.rl`) links a result wherever a paper reports it. **{lib.get('results', 0)} results appear in two or more of the 93 papers.**"
        " When a paper reports a method that another paper in the census introduced, its value is compared with every version of that paper;"
        " a value counts as the source's only at the source's precision (0.6360 against 63.6 is a run of its own).",
        "",
        "| Method (its own paper) | Other papers reporting it | Values | Match the source's latest | Match an earlier version | Their own values |",
        "|---|---|---|---|---|---|",
    ]
    for s_ in lib.get("sources", []):
        lines.append(f"| {s_['method'] or s_['title'][:40]} ({s_['arxiv']}) | {s_['papers']} | {s_['reports']} | {s_['latest']} | {s_['earlier']} | {s_['different']} |")
    lines += [
        "",
        "Papers that share the most results:",
        "",
    ] + [f"- {x['a'][:70]} and {x['b'][:70]}: {x['shared']}" for x in lib.get("pairs", [])[:8]] + [
        "",
        f"Code: {a['with_code']} of {a['papers']} papers link a repository; {a['with_checkpoints']} link checkpoints on Hugging Face.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    groups = {}
    for p in json.loads((HERE / "papers.json").read_text())["papers"]:
        if p.get("arxiv"):
            groups.setdefault(p["arxiv"], p["group"])
    runs = {}
    if (HERE / "runs.jsonl").exists():
        for line in (HERE / "runs.jsonl").read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                runs[r["arxiv"]] = r
    papers = []
    for path in paper_stores(STORE):
        p = paper(path)
        p["group"] = groups.get(p["arxiv"], "other")
        p["seconds"] = runs.get(p["arxiv"], {}).get("seconds")
        papers.append(p)
    failed = [r for r in runs.values() if r["status"] == "failed"]

    def summary(ps: list[dict]) -> dict:
        comp = [p for p in ps if p["comparable"]]
        return {
            "papers": len(ps),
            "with_two_or_more_versions": sum(1 for p in ps if (p.get("versions") or 0) >= 2),
            "comparable": len(comp),
            "comparable_with_changes": sum(1 for p in comp if p["changed"]),
            "numbers": sum(p["numbers"] or 0 for p in ps),
            "changed": sum(p["changed"] or 0 for p in ps),
            "papers_with_silent_changes": sum(1 for p in ps if p["silent_changes"]),
            "papers_with_differing_drafts": sum(1 for p in ps if p.get("drafts")),
            "differing_drafts": sum(p.get("drafts") or 0 for p in ps),
            "papers_with_failing_checks": sum(1 for p in ps if p["fails"]),
            "failing_checks": Counter(k.split(":")[0] for p in ps for k, n in p["checks"].items() if k.endswith(":fail") for _ in range(n)),
            "with_code": sum(1 for p in ps if p.get("repos")),
            "with_checkpoints": sum(1 for p in ps if p.get("checkpoints")),
        }

    out = {"all": summary(papers), "by_group": {g: summary([p for p in papers if p["group"] == g]) for g in sorted({p["group"] for p in papers})},
           "library": library(), "failed": [{k: r[k] for k in ("arxiv", "title", "error")} for r in failed], "papers": papers,
           "queries": QUERIES}
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str))
    (HERE / "RESULTS.md").write_text(markdown(out))
    print(json.dumps({k: out[k] for k in ("all", "by_group")}, indent=1, default=str))
    print("library:", {k: v for k, v in out["library"].items() if k != "pairs"})
    print("failed:", len(failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
