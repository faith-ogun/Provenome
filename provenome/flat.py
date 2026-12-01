"""The plain-search comparison for the evaluation: the same facts as the stores hold, as text documents a model can
search but not traverse.

Every node of a paper's store becomes one short document (a number with its value in every version and any draft, a
table with its caption, a commit with its date and message, an issue, a check, a checkpoint...), and every report in
the library store becomes one too. A keyword search (BM25) over them is the model's only tool. What is missing is what
a graph adds: following relationships, filtering by date and counting inside a query.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

import relate

TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def _rows(conn, q: str) -> list[dict]:
    return [dict(r) for r in conn.execute(q)]


def documents(store: Path, library: Path | None = None) -> list[dict]:
    """One document per fact, from a paper's store and (optionally) the library store."""
    docs: list[dict] = []

    def add(kind: str, text: str) -> None:
        docs.append({"id": f"{kind}-{len(docs)}", "kind": kind, "text": " ".join(str(text).split())})

    conn = relate.connect(str(store), read_only=True)
    try:
        for p in _rows(conn, "MATCH (p:Paper) RETURN p.arxiv AS a, p.title AS t, p.method AS m, p.comments AS c"):
            add("paper", f"Paper arXiv {p['a']}: {p['t']}. Method: {p['m']}. arXiv comments: {p['c']}")
        for v in _rows(conn, "MATCH (v:Version) RETURN v.name AS n, v.date AS d, v.source AS s ORDER BY v.n"):
            add("version", f"arXiv version {v['n']} posted {v['d']} (source: {v['s']})")
        for t in _rows(conn, "MATCH (t:Table)-[i:IN]->(v:Version) RETURN t.number AS n, t.caption AS c, collect(v.name) AS vs"):
            add("table", f"Table {t['n']} (printed in {', '.join(t['vs'])}): {t['c']}")
        for n in _rows(conn, """
                MATCH (n:Number)-[:OF]->(t:Table)
                OPTIONAL MATCH (n)-[v:VALUE_IN]->(ver:Version)
                WITH n, t, ver, v ORDER BY ver.n
                WITH n, t, collect(ver.name + ' ' + coalesce(v.text, toString(v.value))) AS printed
                OPTIONAL MATCH (n)-[d:DRAFT_IN]->(dv:Version)
                RETURN t.number AS t, n.row AS r, n.column AS c, printed, collect(dv.name + ' ' + coalesce(d.text, toString(d.value))) AS drafts"""):
            drafts = f"; commented-out draft in {', '.join(n['drafts'])}" if n["drafts"] else ""
            add("number", f"Table {n['t']}, row {n['r']}, column {n['c']}: printed {'; '.join(n['printed'])}{drafts}")
        for c in _rows(conn, "MATCH (cl:Claim) RETURN cl.version AS v, cl.phrase AS p, cl.text AS t"):
            add("claim", f"Abstract claim in {c['v']}: “{c['p']}”. {c['t']}")
        for c in _rows(conn, "MATCH (c:Check) RETURN c.version AS v, c.severity AS s, c.title AS t, c.detail AS d"):
            add("check", f"Check ({c['s']}, {c['v']}): {c['t']}. {c['d']}")
        for r in _rows(conn, "MATCH (r:Repo) RETURN r.url AS u"):
            add("repo", f"Code repository: {r['u']}")
        for c in _rows(conn, "MATCH (c:Commit) RETURN c.short AS s, c.sha AS h, c.date AS d, c.message AS m, c.author AS a"):
            add("commit", f"Commit {c['s']} ({c['h']}) on {c['d']} by {c['a']}: {c['m']}")
        for i in _rows(conn, "MATCH (i:Issue) RETURN i.number AS n, i.state AS s, i.created AS c, i.title AS t, i.excerpt AS e"):
            add("issue", f"Issue #{i['n']} ({i['s']}, opened {i['c']}): {i['t']}. {i['e'] or ''}")
        for k in _rows(conn, "MATCH (k:Checkpoint) RETURN k.id AS i, k.created AS c, k.kind AS k, k.revisions AS r"):
            add("checkpoint", f"Hugging Face {k['k']} {k['i']} created {k['c']}, {k['r']} revisions")
        for r in _rows(conn, "MATCH (k:Checkpoint)-[:REVISION]->(r:Revision) RETURN k.id AS k, r.date AS d, r.title AS t"):
            add("revision", f"Revision of {r['k']} on {r['d']}: {r['t']}")
        for r in _rows(conn, "MATCH (r:Rebuild)-[:REBUILDS]->(n:Number) RETURN n.row AS row, n.column AS col, r.final AS f, r.best AS b, r.machine AS m, r.date AS d"):
            add("rebuild", f"Rebuild of {r['row']} ({r['col']}) on {r['m']}, {r['d']}: {r['f']} after the last epoch, {r['b']} at the best")
        for n in _rows(conn, "MATCH (n:Note) RETURN n.title AS t, n.text AS x, n.source AS s"):
            add("note", f"Reviewer note: {n['t']}. {n['x']} (source: {n['s']})")
    finally:
        conn.close()
    if library and library.exists():
        conn = relate.connect(str(library), read_only=True)
        try:
            for r in _rows(conn, """
                    MATCH (r:Report)-[:OF]->(x:Result), (r)-[:IN]->(p:Paper)
                    RETURN p.method AS m, p.arxiv AS a, r.table AS t, r.row AS row, r.column AS col, r.versions AS vs,
                           r.values AS vals, x.key AS key"""):
                printed = "; ".join(f"{v} {x}" for v, x in zip(r["vs"], r["vals"]))
                add("report", f"{r['m']} (arXiv {r['a']}) Table {r['t']}, row {r['row']}, column {r['col']}: printed {printed}. "
                              f"Result: {r['key']}")
        finally:
            conn.close()
    return docs


class Search:
    """BM25 over the documents; the only tool the plain-search condition has."""

    def __init__(self, docs: list[dict]):
        self.docs = docs
        self.toks = [TOKEN.findall(d["text"].lower()) for d in docs]
        self.avg = sum(map(len, self.toks)) / max(1, len(self.toks))
        df = Counter(t for toks in self.toks for t in set(toks))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(toks) for toks in self.toks]
        self.queries: list[str] = []

    def search(self, query: str, limit: int = 10) -> str:
        self.queries.append(query)
        q = TOKEN.findall(query.lower())
        scored = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf.get(t, 0) * f * 2.5 / (f + 1.5 * (0.25 + 0.75 * len(self.toks[i]) / self.avg))
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        hits = [self.docs[i]["text"] for _, i in scored[: max(1, min(int(limit), 25))]]
        return json.dumps({"hits": hits, "total_matching": len(scored)})
