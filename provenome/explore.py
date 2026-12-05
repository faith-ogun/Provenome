"""The Explore page: the store's shape, and example queries for its console.

The examples work on any paper's store. The evaluation's questions about this paper are added after
them, each with the Cypher that computes its answer, so a judge can check every expected answer here.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from .ledger import STALE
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


LIBRARY_EXAMPLES = [
    {
        "title": "Every result reported in two or more papers",
        "kind": "graph",
        "cypher": """MATCH (x:Result)<-[:OF]-(r:Report)-[:IN]->(p:Paper)
WITH x, collect(p.method + ' ' + toString(r.last)) AS reports
RETURN x.key AS result, size(reports) AS papers, reports
ORDER BY papers DESC, result""",
    },
    {
        "title": "Reports compared with the paper that introduced the method",
        "kind": "changed",
        "cypher": """MATCH (r:Report)-[s:SAME_RESULT]->(h:Report)-[:IN]->(home:Paper), (r)-[:IN]->(p:Paper)
RETURN p.method AS paper, r.row AS row, r.column AS column, r.last AS value, r.scale AS scale,
       home.method AS source, h.versions AS source_versions, h.values AS source_values, s.verdict AS verdict""",
    },
    {
        "title": "Quotes of a value that a later version changed",
        "kind": "draft",
        "cypher": """MATCH (r:Report)-[s:SAME_RESULT {verdict: 'earlier'}]->(h:Report)-[:IN]->(home:Paper), (r)-[:IN]->(p:Paper)
RETURN p.title AS quoting_paper, r.row AS row, r.last AS quoted, s.version AS from_version,
       home.title AS source, h.last AS source_now""",
    },
    {
        "title": "Pairs of papers and how many results they share",
        "kind": "paper",
        "cypher": """MATCH (a:Paper)<-[:IN]-(:Report)-[:OF]->(x:Result)<-[:OF]-(:Report)-[:IN]->(b:Paper)
WHERE a.arxiv < b.arxiv
RETURN a.method AS paper, b.method AS other, count(DISTINCT x) AS shared
ORDER BY shared DESC""",
    },
    {
        "title": "Methods and the papers that introduced them",
        "kind": "claim",
        "cypher": """MATCH (n:Name)-[:METHOD_OF]->(p:Paper)
OPTIONAL MATCH (x:Result)-[:NAMED]->(n)
RETURN n.name AS method, p.title AS introduced_in, count(x) AS results_shared""",
    },
]


LEDGER_EXAMPLES = [
    {
        "title": "Every answer, with the queries it ran and the numbers they read",
        "kind": "paper",
        "cypher": """MATCH (a:Answer)-[:ABOUT]->(p:Paper)
OPTIONAL MATCH (a)-[:RAN]->(q:Query)
OPTIONAL MATCH (q)-[:READ]->(n:Number)
RETURN p.method AS paper, a.question AS question, a.asked AS asked, count(DISTINCT q) AS queries,
       count(DISTINCT n) AS numbers_read
ORDER BY paper, question""",
    },
    {
        "title": "Answers that read a number which changed between versions",
        "kind": "changed",
        "cypher": """MATCH (a:Answer)-[:RAN]->(:Query)-[:READ]->(n:Number {changed: true})-[:IN]->(p:Paper)
RETURN p.method AS paper, a.question AS question, count(DISTINCT n) AS changed_numbers_read
ORDER BY changed_numbers_read DESC""",
    },
    {
        "title": "Answers given before a version that changed a number they read",
        "kind": "draft",
        "cypher": STALE,
    },
    {
        "title": "The numbers answers read most",
        "kind": "graph",
        "cypher": """MATCH (a:Answer)-[:RAN]->(:Query)-[:READ]->(n:Number)-[:IN]->(p:Paper)
RETURN p.method AS paper, n.table AS table, n.row AS row, n.column AS column, count(DISTINCT a) AS answers
ORDER BY answers DESC, paper
LIMIT 25""",
    },
    {
        "title": "Answers that read another paper's numbers",
        "kind": "claim",
        "cypher": """MATCH (a:Answer)-[:ABOUT]->(home:Paper), (a)-[:RAN]->(:Query)-[:READ]->(n:Number)-[:IN]->(other:Paper)
WHERE other.arxiv <> home.arxiv
RETURN home.method AS asked_about, a.question AS question, other.method AS read_from, count(DISTINCT n) AS numbers""",
    },
    {
        "title": "One answer, query by query",
        "kind": "code",
        "cypher": """MATCH (a:Answer)-[:ABOUT]->(:Paper {method: 'HyenaDNA'})
WITH a ORDER BY a.question LIMIT 1
MATCH (a)-[r:RAN]->(q:Query)
OPTIONAL MATCH (q)-[:READ]->(n:Number)
RETURN a.question AS question, r.step AS step, q.store AS store, q.cypher AS cypher, count(n) AS numbers_read
ORDER BY step""",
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
    chosen = {"library": LIBRARY_EXAMPLES, "census": LIBRARY_EXAMPLES, "ledger": LEDGER_EXAMPLES}.get(arxiv, EXAMPLES)
    out = [dict(e, source="example") for e in chosen]
    for q in _questions():
        if q.get("store", q.get("paper")) == arxiv:
            out.append({"title": q["question"], "kind": "eval", "source": "evaluation",
                        "answer": q["answer"], "cypher": inline(q["cypher"], q.get("params"))})
    return out
