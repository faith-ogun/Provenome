"""The Explore page: the store's shape, and example queries for its console.

The examples work on any paper's store. The evaluation's questions about this paper are added after
them, each with the Cypher that computes its answer, so a judge can check every expected answer here.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from .pipeline import ROOT

EXAMPLES = [
    {
        "title": "Every number that changed between versions",
        "kind": "changed",
        "cypher": """MATCH (n:Number)-[:OF]->(t:Table)
WHERE n.changed
RETURN t.number AS table, n.row AS row, n.column AS column, n.first AS first, n.last AS last
ORDER BY abs(n.last - n.first) DESC
LIMIT 25""",
    },
    {
        "title": "Hidden drafts that disagree with the printed value",
        "kind": "draft",
        "cypher": """MATCH (n:Number)-[d:DRAFT_IN]->(v:Version)<-[p:VALUE_IN]-(n)
WHERE abs(d.value - p.value) > 0.05
RETURN v.name AS version, n.row AS row, n.column AS column, p.value AS printed, d.value AS draft
LIMIT 25""",
    },
    {
        "title": "From a failing check to the issues about the same table",
        "kind": "check",
        "cypher": """MATCH (c:Check {severity: 'fail'})-[:FLAGS]->(n:Number)-[:OF]->(t:Table)<-[:MENTIONS]-(i:Issue)
RETURN DISTINCT c.title AS check, t.number AS table, i.number AS issue, i.title AS title
LIMIT 25""",
    },
    {
        "title": "Commits made between the first and last version",
        "kind": "code",
        "cypher": """MATCH (v:Version)
WITH min(v.date) AS first, max(v.date) AS last
MATCH (c:Commit) WHERE first < c.date < last
RETURN c.date AS date, c.short AS sha, c.message AS message
ORDER BY date
LIMIT 25""",
    },
    {
        "title": "Claims in the abstract and the tables they cite",
        "kind": "claim",
        "cypher": """MATCH (cl:Claim)-[:CITES]->(t:Table)
OPTIONAL MATCH (c:Check)-[:FLAGS]->(cl)
RETURN cl.version AS version, cl.phrase AS claim, t.number AS table, c.title AS check""",
    },
    {
        "title": "Each version and what it printed",
        "kind": "paper",
        "cypher": """MATCH (v:Version)
OPTIONAL MATCH (t:Table)-[:IN]->(v)
OPTIONAL MATCH (n:Number)-[:VALUE_IN]->(v)
RETURN v.name AS version, v.date AS date, count(DISTINCT t) AS tables, count(DISTINCT n) AS numbers
ORDER BY version""",
    },
    {
        "title": "One number and everything one hop away",
        "kind": "graph",
        "cypher": """MATCH (n:Number) WHERE n.changed
WITH n LIMIT 1
MATCH (n)-[r]-(x)
RETURN n.row + ' · ' + n.column AS number, type(r) AS relationship, labels(x)[0] AS label,
       coalesce(x.name, x.number, x.title, x.short, x.id) AS other""",
    },
]


def _literal(v) -> str:
    if isinstance(v, str):
        return "'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'"
    if isinstance(v, bool):
        return "true" if v else "false"
    return json.dumps(v)


def inline(cypher: str, params: dict | None) -> str:
    """Put the parameters into the query text, so the console can run it as it stands."""
    params = params or {}
    return re.sub(r"\$(\w+)", lambda m: _literal(params[m.group(1)]) if m.group(1) in params else m.group(0), cypher)


@lru_cache(maxsize=1)
def _questions() -> list[dict]:
    f = ROOT / "evals" / "questions.json"
    return json.loads(f.read_text())["questions"] if f.exists() else []


def examples(arxiv: str) -> list[dict]:
    out = [dict(e, source="example") for e in EXAMPLES]
    for q in _questions():
        if q.get("paper") == arxiv:
            out.append({"title": q["question"], "kind": "eval", "source": "evaluation",
                        "answer": q["answer"], "cypher": inline(q["cypher"], q.get("params"))})
    return out
