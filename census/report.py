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
        pairs = [dict(r) for r in conn.execute("""
            MATCH (a:Paper)<-[:IN]-(:Report)-[:OF]->(x:Result)<-[:OF]-(:Report)-[:IN]->(b:Paper) WHERE a.arxiv < b.arxiv
            RETURN a.title AS a, b.title AS b, count(DISTINCT x) AS shared ORDER BY shared DESC LIMIT 15""")]
    finally:
        conn.close()
    return {**shared, "verdicts": verdicts, "earlier": earlier, "pairs": pairs}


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
    print(json.dumps({k: out[k] for k in ("all", "by_group")}, indent=1, default=str))
    print("library:", {k: v for k, v in out["library"].items() if k != "pairs"})
    print("failed:", len(failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
