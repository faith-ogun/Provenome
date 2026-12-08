"""Read-only API over the Relate stores, plus background ingestion jobs.

Every read opens the paper's store read-only, runs Cypher, and closes it. Responses carry
the Cypher they ran, so the site can show the query behind each panel. Relate allows one
connection per store at a time in a process, so reads of one store are serialised by a lock.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections import defaultdict
from pathlib import Path

import relate
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .explore import inline
from .ledger import NAME as LEDGER_NAME, keys, unique
from .library import NAME as LIBRARY_NAME, paper_stores
from .pipeline import STAGES, STORE, ingest
from .sources.arxiv import parse_id

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
app = FastAPI(title="Provenome", docs_url="/api/docs", openapi_url="/api/openapi.json")
# Compressed, a store's load script and Relate's WebAssembly engine are about a third of their size.
app.add_middleware(GZipMiddleware, minimum_size=2000)
# The hosted copy (Cloud Run, PROVENOME_HOSTED=1) asks search engines to stay away and caps Ask per day,
# so a public link cannot run up the model's bill. Locally neither applies.
HOSTED = os.environ.get("PROVENOME_HOSTED") == "1"
ASK_DAILY = int(os.environ.get("PROVENOME_ASK_DAILY", "40"))
# The online copy also stops at a euro figure a day, measured two ways: its own count of every model call (spend.Meter)
# and Google's meter for the whole project (Cloud Monitoring), which survives the container restarting.
ASK_DAILY_EUR = float(os.environ.get("PROVENOME_ASK_DAILY_EUR", "2"))
_spent: dict = {"day": None, "meter": None}
_asked = {"day": "", "n": 0}


@app.middleware("http")
async def _no_index(request: Request, call_next):
    response = await call_next(request)
    if HOSTED:
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@app.get("/robots.txt", include_in_schema=False)
def robots():
    return PlainTextResponse("User-agent: *\nDisallow: /\n" if HOSTED else "User-agent: *\nAllow: /\n")
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(path: Path) -> threading.Lock:
    """One lock per store, created safely when two requests arrive together."""
    with _locks_guard:
        return _locks.setdefault(str(path), threading.Lock())


CENSUS_LIBRARY = ROOT / "census" / "library.rl"  # the 93-paper census's library store, committed (5 Dec 2026)


def _path(arxiv: str) -> Path:
    p = CENSUS_LIBRARY if arxiv == "census" else STORE / f"{arxiv.replace('/', '_')}.rl"
    if not p.exists():
        raise HTTPException(404, f"No store for {arxiv}. Add the paper first.")
    return p


def _plain(v):
    """Relate values to JSON: nodes and relationships become their properties."""
    if isinstance(v, (relate.Node, relate.Relationship)):
        return {k: _plain(x) for k, x in dict(v).items()} if hasattr(v, "keys") else _plain(getattr(v, "properties", {}))
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


class Store:
    """One read-only session on a paper's store; records every query it runs."""

    def __init__(self, arxiv: str):
        self.path = _path(arxiv)
        self.lock = _lock(self.path)
        self.cypher: list[str] = []

    def __enter__(self):
        self.lock.acquire()
        try:
            self.conn = relate.connect(str(self.path), read_only=True)
        except Exception:
            self.lock.release()
            raise
        return self

    def __exit__(self, *exc):
        try:
            self.conn.close()
        finally:
            self.lock.release()

    def rows(self, q: str, **params) -> list[dict]:
        # Recorded with its parameters written in, so it runs as shown (the Explore page's console takes it).
        self.cypher.append(inline(" ".join(q.split()), params))
        return [{k: _plain(v) for k, v in dict(r).items()} for r in self.conn.execute(q, params)]

    def one(self, q: str, **params) -> dict:
        r = self.rows(q, **params)
        return r[0] if r else {}


# ------------------------------------------------------------------ the library store

def _relink() -> None:
    """Rebuild store/library.rl in its own process: this one may hold the paper stores open, and Relate
    allows one connection per store per process."""
    with _lock(STORE / LIBRARY_NAME):
        subprocess.run([sys.executable, "-m", "provenome", "link", "--store", str(STORE)], cwd=ROOT,
                       capture_output=True, timeout=600)


def _library_ready() -> bool:
    if not (STORE / LIBRARY_NAME).exists():
        _relink()
    return (STORE / LIBRARY_NAME).exists()


def _reledger() -> None:
    """Rebuild store/ledger.rl (every answer with its queries and the numbers they read) in its own process."""
    with _lock(STORE / LEDGER_NAME):
        subprocess.run([sys.executable, "-m", "provenome.ledger", "build", str(STORE)], cwd=ROOT,
                       capture_output=True, timeout=600)


def _asked_about(arxiv: str, number_id: str) -> tuple[list[dict], list[str]]:
    """The answers whose queries read this number, from the ledger store."""
    if not (STORE / LEDGER_NAME).exists():
        return [], []
    with Store("ledger") as s:
        rows = s.rows("""
            MATCH (n:Number {key: $key})<-[:READ]-(:Query)<-[r:RAN]-(a:Answer)-[:ABOUT]->(p:Paper)
            RETURN a.question AS question, a.asked AS asked, a.model AS model, a.saved AS saved, a.arxiv AS arxiv,
                   p.method AS paper, count(r) AS queries ORDER BY asked DESC, question""", key=f"{arxiv}|{number_id}")
    return rows, s.cypher


def _elsewhere(arxiv: str, slug: str) -> tuple[list[dict], list[str]]:
    """The same result reported by other papers, from the library store, with how each compares."""
    if not _library_ready():
        return [], []
    with Store("library") as s:
        rows = s.rows("""
            MATCH (me:Report {paper: $arxiv, slug: $slug})-[:OF]->(x:Result)<-[:OF]-(o:Report)-[:IN]->(p:Paper)
            WHERE o.id <> me.id
            OPTIONAL MATCH (o)-[a:SAME_RESULT]->(me)
            OPTIONAL MATCH (me)-[b:SAME_RESULT]->(o)
            RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method, o.slug AS slug, o.table AS table,
                   o.row AS row, o.column AS column, o.versions AS versions, o.values AS values, o.scale AS scale,
                   me.scale AS my_scale, a.verdict AS they_match_us, a.version AS they_match_version,
                   b.verdict AS we_match_them, b.version AS we_match_version
            ORDER BY arxiv""", arxiv=arxiv, slug=slug)
    return rows, s.cypher


@app.get("/api/library")
def library():
    """Every result reported in two or more papers, each paper's values, and how they compare with the
    paper that introduced the method."""
    if not _library_ready():
        return {"papers": 0, "results": [], "verdicts": {}, "cypher": []}
    with Store("library") as s:
        papers = s.one("MATCH (p:Paper) RETURN count(p) AS n")["n"]
        results = s.rows("""
            MATCH (x:Result)<-[:OF]-(r:Report)-[:IN]->(p:Paper)
            OPTIONAL MATCH (r)-[c:SAME_RESULT]->(:Report)
            OPTIONAL MATCH (:Name)-[:METHOD_OF]->(home:Paper) WHERE home.arxiv = p.arxiv AND (x)-[:NAMED]->(:Name)-[:METHOD_OF]->(home)
            WITH x, r, p, c, home ORDER BY home IS NULL, p.arxiv
            RETURN x.key AS key, x.papers AS papers,
                   collect({arxiv: p.arxiv, title: p.title, method: p.method, slug: r.slug, table: r.table, row: r.row,
                            column: r.column, versions: r.versions, values: r.values, scale: r.scale,
                            home: home IS NOT NULL, verdict: c.verdict, version: c.version}) AS reports""")
        verdicts = s.rows("MATCH ()-[c:SAME_RESULT]->() RETURN c.verdict AS verdict, count(*) AS n")
    order = {"earlier": 0, "different": 1, "latest": 2}
    results.sort(key=lambda r: (min(order.get(x["verdict"], 3) for x in r["reports"]), -r["papers"], r["key"]))
    return {"papers": papers, "results": results, "verdicts": {v["verdict"]: v["n"] for v in verdicts}, "cypher": s.cypher}


@app.get("/api/library/search")
def library_search(q: str = ""):
    """Every table in the library whose caption or row and column names match, searched with Relate's
    full-text index (BM25) and followed in the same statement to its paper and any shared results."""
    from .library import SEARCH, fts_query
    text = fts_query(q)
    if not text or not _library_ready():
        return {"query": text, "tables": [], "cypher": []}
    with Store("library") as s:
        rows = s.rows(SEARCH, text=text)
    return {"query": text, "tables": rows, "cypher": s.cypher}


@app.get("/api/census")
def census():
    """What the census found across 93 papers (census/results.json, written by census/report.py), and which
    of its papers are already in the library."""
    f = ROOT / "census" / "results.json"
    if not f.exists():
        raise HTTPException(404, "No census results. Run census/run.py, then census/report.py.")
    out = json.loads(f.read_text())
    out["in_library"] = [p.stem.replace("_", "/") for p in paper_stores(STORE)]
    return out


# ------------------------------------------------------------------ papers

@app.get("/api/papers")
def papers():
    out = []
    for p in paper_stores(STORE):
        try:
            with Store(p.stem) as s:
                out.append(s.one("""
                    MATCH (p:Paper)
                    OPTIONAL MATCH (v:Version)-[:OF]->(p) WITH p, count(v) AS versions
                    OPTIONAL MATCH (n:Number) WITH p, versions, count(n) AS numbers, sum(CASE WHEN n.changed THEN 1 ELSE 0 END) AS changed
                    OPTIONAL MATCH (c:Check) WITH p, versions, numbers, changed,
                        sum(CASE WHEN c.severity = 'fail' THEN 1 ELSE 0 END) AS fails, count(c) AS findings
                    RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method, p.comments AS comments,
                           p.ingested AS ingested, versions, numbers, changed, fails, findings"""))
        except Exception:
            continue
    return {"papers": out}


@app.get("/api/papers/{arxiv}")
def paper(arxiv: str):
    with Store(arxiv) as s:
        p = s.one("MATCH (p:Paper) RETURN properties(p) AS p")["p"]
        versions = s.rows("MATCH (v:Version) RETURN properties(v) AS v ORDER BY v.n")
        counts = s.one("""
            MATCH (n:Number)
            RETURN count(n) AS numbers, sum(CASE WHEN n.changed THEN 1 ELSE 0 END) AS changed,
                   sum(CASE WHEN n.has_draft THEN 1 ELSE 0 END) AS drafted""")
        tables = s.one("MATCH (t:Table) WHERE t.printed RETURN count(t) AS tables")
        checks = s.rows("MATCH (c:Check) RETURN c.severity AS severity, count(*) AS n")
        claims = s.rows("""
            MATCH (c:Claim)-[:IN]->(v:Version)
            OPTIONAL MATCH (c)-[:CITES]->(t:Table)
            OPTIONAL MATCH (k:Check)-[:FLAGS]->(c)
            RETURN properties(c) AS claim, v.name AS version, t.number AS table, t.key AS table_key,
                   collect(properties(k)) AS checks, v.n AS vn, c.id AS cid ORDER BY vn, cid""")
        repo = s.one("""
            OPTIONAL MATCH (r:Repo)
            OPTIONAL MATCH (c:Commit)
            OPTIONAL MATCH (i:Issue)
            RETURN properties(r) AS repo, count(DISTINCT c) AS commits, count(DISTINCT i) AS issues,
                   count(DISTINCT CASE WHEN i.reproduce THEN i END) AS reproduce""")
        between = s.one("""
            MATCH (first:Version {n: 1}), (last:Version) WITH first, last ORDER BY last.n DESC LIMIT 1
            OPTIONAL MATCH (c:Commit) WHERE first.date < c.date < last.date
            RETURN count(c) AS commits_between""")
        extra = s.one("""
            OPTIONAL MATCH (k:Checkpoint) WITH count(k) AS checkpoints
            OPTIONAL MATCH (r:Rebuild) WITH checkpoints, count(r) AS rebuilds
            OPTIONAL MATCH (n:Note) RETURN checkpoints, rebuilds, count(n) AS notes""")
        # The number with the most to tell: rebuilt, then flagged by a real finding, then a result (not a size,
        # time or count) of the paper's own method, then the largest change relative to its first value.
        headline = s.one("""
            MATCH (p:Paper) MATCH (n:Number)-[:OF]->(t:Table) WHERE n.changed
            OPTIONAL MATCH (c:Check)-[:FLAGS]->(n) WHERE c.kind <> 'changed' AND c.severity IN ['fail', 'warn']
            OPTIONAL MATCH (r:Rebuild)-[:REBUILDS]->(n)
            WITH n, t, count(DISTINCT c) AS flags, count(DISTINCT r) AS rebuilt,
                 n.ours OR (p.method IS NOT NULL AND toLower(n.row) CONTAINS toLower(p.method)) AS own,
                 (n.column + ' ' + n.row) =~ '(?i).*(#|param|sample|flop|hour|time|memory|size|token|seconds|latency|generations|count|number of).*' AS sizelike
            RETURN n.slug AS slug, n.row AS row, n.column AS column, t.number AS table, flags, rebuilt,
                   CASE WHEN n.first = 0 THEN 0.0 ELSE abs(n.last - n.first) / abs(n.first) END AS rel
            ORDER BY rebuilt DESC, flags DESC, sizelike ASC, own DESC, rel DESC LIMIT 1""")
    return {"paper": p, "versions": [v["v"] for v in versions], "counts": {**counts, **tables, **between, **extra,
            "commits": repo.get("commits", 0), "issues": repo.get("issues", 0), "reproduce": repo.get("reproduce", 0),
            "checks": {c["severity"]: c["n"] for c in checks}},
            "repo": repo.get("repo"), "claims": claims, "headline": headline or None, "cypher": s.cypher}


@app.get("/api/papers/{arxiv}/tables")
def tables(arxiv: str):
    with Store(arxiv) as s:
        ts = s.rows("""
            MATCH (t:Table)
            OPTIONAL MATCH (t)-[i:IN]->(v:Version)
            WITH t, collect({version: v.name, number: i.number, caption: i.caption, header: i.header, rows: i.rows}) AS appears
            OPTIONAL MATCH (t)-[d:DRAFT_IN]->(dv:Version)
            RETURN properties(t) AS table, appears, collect(dv.name) AS drafts, t.number AS tnum, t.printed AS printed
            ORDER BY printed DESC, tnum""")
        nums = s.rows("""
            MATCH (n:Number)-[:OF]->(t:Table)
            OPTIONAL MATCH (n)-[val:VALUE_IN]->(v:Version)
            WITH n, t, collect({version: v.name, value: val.value, text: val.text, bold: val.bold, margin: val.margin}) AS values
            OPTIONAL MATCH (n)-[dr:DRAFT_IN]->(dv:Version)
            WITH n, t, values, collect({version: dv.name, value: dr.value, text: dr.text}) AS drafts
            OPTIONAL MATCH (c:Check)-[:FLAGS]->(n)
            WITH n, t, values, drafts, collect(DISTINCT c.severity) AS flags
            OPTIONAL MATCH (r:Rebuild)-[:REBUILDS]->(n)
            RETURN t.key AS table, n.slug AS slug, n.row AS row, n.column AS column, n.ours AS ours, n.changed AS changed,
                   n.position AS position, values, [d IN drafts WHERE d.version IS NOT NULL] AS drafts, flags,
                   r.final AS rebuilt ORDER BY n.position""")
    by = defaultdict(list)
    for n in nums:
        by[n["table"]].append(n)
    return {"tables": [{**t["table"], "appears": [a for a in t["appears"] if a.get("version")], "drafts": t["drafts"],
                        "numbers": by[t["table"]["key"]]} for t in ts], "cypher": s.cypher}


@app.get("/api/papers/{arxiv}/numbers/{slug}")
def number(arxiv: str, slug: str):
    with Store(arxiv) as s:
        n = s.one("""
            MATCH (n:Number {slug: $slug})-[:OF]->(t:Table)
            RETURN properties(n) AS number, properties(t) AS table""", slug=slug)
        if not n:
            raise HTTPException(404, "No such number")
        values = s.rows("""
            MATCH (n:Number {slug: $slug})-[r:VALUE_IN]->(v:Version)
            RETURN v.name AS version, v.date AS date, r.value AS value, r.text AS text, r.raw AS raw, r.bold AS bold,
                   r.margin AS margin ORDER BY v.n""", slug=slug)
        drafts = s.rows("""
            MATCH (n:Number {slug: $slug})-[r:DRAFT_IN]->(v:Version)
            RETURN v.name AS version, r.value AS value, r.text AS text, r.raw AS raw, r.file AS file ORDER BY v.n""", slug=slug)
        appears = s.rows("""
            MATCH (:Number {slug: $slug})-[:OF]->(t:Table)-[i:IN]->(v:Version)
            RETURN v.name AS version, i.number AS number, i.caption AS caption, i.file AS file ORDER BY v.n""", slug=slug)
        checks = s.rows("""
            MATCH (c:Check)-[:FLAGS]->(:Number {slug: $slug}) RETURN properties(c) AS check
            UNION
            MATCH (c:Check)-[:FLAGS]->(:Claim)-[:CITES]->(:Table)<-[:OF]-(:Number {slug: $slug}) RETURN properties(c) AS check""", slug=slug)
        claims = s.rows("""
            MATCH (:Number {slug: $slug})-[:OF]->(t:Table)<-[:CITES]-(c:Claim)-[:IN]->(v:Version)
            RETURN v.name AS version, c.phrase AS phrase, c.text AS text ORDER BY v.n""", slug=slug)
        # The window in which the value changed: between the last version with the old value and the first with the new.
        window = None
        for a, b in zip(values, values[1:]):
            if a["value"] is not None and b["value"] is not None and abs(a["value"] - b["value"]) > 1e-9:
                window = (a["version"], a["date"], b["version"], b["date"])
                break
        commits, revisions = [], []
        if window:
            commits = s.rows("""
                MATCH (c:Commit) WHERE $start < c.date < $end
                OPTIONAL MATCH (c)-[:TOUCHES]->(f:File)
                RETURN c.sha AS sha, c.short AS short, c.date AS date, c.message AS message, c.author AS author,
                       collect(f.path)[..8] AS files, c.files_touched AS files_touched ORDER BY c.date""",
                start=window[1], end=window[3])
            revisions = s.rows("""
                MATCH (k:Checkpoint)-[:REVISION]->(r:Revision) WHERE $start < r.date < $end
                RETURN k.id AS checkpoint, r.date AS date, r.title AS title ORDER BY r.date""",
                start=window[1], end=window[3])
        checkpoints = s.rows("""
            MATCH (k:Checkpoint)
            RETURN k.id AS id, k.kind AS kind, k.created AS created, k.license AS license, k.revisions AS revisions,
                   k.weights AS weights ORDER BY k.created""")
        issues = s.rows("""
            MATCH (:Number {slug: $slug})-[:OF]->(t:Table)<-[m:MENTIONS]-(i:Issue)
            RETURN i.number AS number, i.title AS title, i.state AS state, i.created AS created, i.url AS url,
                   i.reproduce AS reproduce, i.comments AS comments, m.how AS how ORDER BY i.created""", slug=slug)
        notes = s.rows("""
            MATCH (note:Note)-[:ABOUT]->(x) WHERE (x:Number AND x.slug = $slug)
               OR (x:Table AND EXISTS { (:Number {slug: $slug})-[:OF]->(x) })
            RETURN DISTINCT properties(note) AS note""", slug=slug)
        rebuild = s.one("""
            MATCH (r:Rebuild)-[:REBUILDS]->(:Number {slug: $slug})
            OPTIONAL MATCH (r)-[:USED]->(x)
            RETURN properties(r) AS rebuild, collect(coalesce(x.id, x.short)) AS used""", slug=slug)
        repo = s.one("OPTIONAL MATCH (r:Repo) RETURN r.url AS url")
    if rebuild.get("rebuild"):
        rebuild["rebuild"]["seeds"] = json.loads(rebuild["rebuild"]["seeds"])
    elsewhere, elsewhere_cypher = _elsewhere(arxiv, slug)
    asked, asked_cypher = _asked_about(arxiv, n["number"]["id"])
    return {**n, "elsewhere": elsewhere, "elsewhere_cypher": elsewhere_cypher, "asked": asked, "asked_cypher": asked_cypher, "values": values, "drafts": drafts, "appears": appears, "checks": [c["check"] for c in checks],
            "claims": claims, "window": window, "commits": commits, "revisions": revisions, "checkpoints": checkpoints,
            "issues": issues, "notes": [x["note"] for x in notes], "rebuild": rebuild or None, "repo": repo.get("url"),
            "cypher": s.cypher}


@app.get("/api/papers/{arxiv}/timeline")
def timeline(arxiv: str):
    with Store(arxiv) as s:
        ev = s.rows("""
            MATCH (v:Version) RETURN 'paper' AS kind, v.date AS date, 'Paper ' + v.name + ' on arXiv' AS title,
                v.name AS ref, null AS url, toString(v.tables) + ' printed tables' AS detail
            UNION ALL
            MATCH (c:Commit) RETURN 'code' AS kind, c.date AS date, c.message AS title, c.short AS ref, null AS url,
                c.author + ' · ' + toString(c.files_touched) + ' files' AS detail
            UNION ALL
            MATCH (k:Checkpoint) RETURN 'checkpoint' AS kind, k.created AS date, k.id + ' published' AS title,
                k.id AS ref, null AS url, toString(k.revisions) + ' revisions' AS detail
            UNION ALL
            MATCH (i:Issue) WHERE i.reproduce OR EXISTS { (i)-[:MENTIONS]->(:Table) }
            RETURN 'issue' AS kind, i.created AS date, '#' + toString(i.number) + ' ' + i.title AS title,
                '#' + toString(i.number) AS ref, i.url AS url,
                CASE WHEN i.reproduce THEN 'About reproducing results · ' ELSE '' END + i.state AS detail
            UNION ALL
            MATCH (r:Rebuild)-[:REBUILDS]->(n:Number)
            RETURN 'rebuild' AS kind, r.date AS date, 'Rebuilt: ' + n.row + ', ' + n.column AS title,
                r.id AS ref, null AS url, r.machine AS detail""")
        repo = s.one("OPTIONAL MATCH (r:Repo) RETURN r.url AS url")
        versions = s.rows("MATCH (v:Version) RETURN v.name AS name, v.date AS date ORDER BY v.n")
    url = repo.get("url")
    for e in ev:
        if e["kind"] == "code" and url:
            e["url"] = f"{url}/commit/{e['ref']}"
        if e["kind"] == "checkpoint":
            e["url"] = f"https://huggingface.co/{e['ref']}"
        if e["kind"] == "paper":
            e["url"] = f"https://arxiv.org/abs/{arxiv}{e['ref']}"
    ev.sort(key=lambda e: e["date"] or "")
    return {"events": ev, "versions": versions, "cypher": s.cypher}


@app.get("/api/papers/{arxiv}/checks")
def checks(arxiv: str):
    with Store(arxiv) as s:
        rows = s.rows("""
            MATCH (c:Check)
            OPTIONAL MATCH (c)-[:FLAGS]->(n:Number)-[:OF]->(t:Table)
            WITH c, collect(DISTINCT {slug: n.slug, row: n.row, column: n.column, table: t.number}) AS numbers
            OPTIONAL MATCH (c)-[:FLAGS]->(cl:Claim)
            RETURN properties(c) AS check, [x IN numbers WHERE x.slug IS NOT NULL] AS numbers,
                   collect(cl.phrase) AS claims""")
    order = {"fail": 0, "warn": 1, "info": 2}
    rows.sort(key=lambda r: (order.get(r["check"]["severity"], 3), r["check"]["kind"]))
    return {"checks": rows, "cypher": s.cypher}


@app.get("/api/papers/{arxiv}/graph")
def graph(arxiv: str, slug: str):
    """The neighbourhood of one number, for the graph view: one hop, and one more through its table."""
    with Store(arxiv) as s:
        near = s.rows("""
            MATCH (n:Number {slug: $slug})-[r]-(x)
            RETURN DISTINCT labels(x)[0] AS label, coalesce(x.key, x.name, x.id, x.sha) AS id,
                   coalesce(x.title, x.caption, x.name, x.id) AS name, type(r) AS rel""", slug=slug)
        via = s.rows("""
            MATCH (:Number {slug: $slug})-[:OF]->(t:Table)-[r]-(x) WHERE NOT x:Number AND NOT x:Version
            RETURN DISTINCT labels(x)[0] AS label, coalesce(x.id, x.key, x.name, toString(x.number)) AS id,
                   coalesce(x.phrase, x.title, x.name, x.id) AS name, type(r) AS rel LIMIT 14""", slug=slug)
    return {"near": near, "via_table": via, "cypher": s.cypher}


@app.get("/api/papers/{arxiv}/schema")
def schema(arxiv: str):
    """The store's shape for the Explore page: its labels, the relationships between them, each label's
    properties, the file, and example queries for the console."""
    from .explore import examples
    with Store(arxiv) as s:
        labels = s.rows("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY n DESC")
        links = s.rows("""
            MATCH (a)-[r]->(b)
            RETURN labels(a)[0] AS source, type(r) AS rel, labels(b)[0] AS target, count(*) AS n ORDER BY n DESC""")
        props = s.rows("CALL db.schema.nodeTypeProperties()")
    by_label: dict[str, list[str]] = defaultdict(list)
    for p in props:
        if p.get("propertyName"):
            by_label[(p.get("nodeLabels") or [""])[0]].append(p["propertyName"])
    for row in labels:
        row["properties"] = sorted(by_label.get(row["label"], []))
    return {"file": f"store/{s.path.name}", "bytes": s.path.stat().st_size,
            "nodes": sum(r["n"] for r in labels), "relationships": sum(r["n"] for r in links),
            "labels": labels, "links": links, "examples": examples(arxiv), "cypher": s.cypher}


_snapshots: dict[str, tuple[tuple, bytes]] = {}


@app.get("/api/papers/{arxiv}/snapshot")
def snapshot(arxiv: str):
    """The store as a load script for Relate's WebAssembly build (provenome/snapshot.py), so the Explore page can load
    the same graph into the browser tab and run queries there. Kept until the store's file changes."""
    from .snapshot import build
    path = _path(arxiv)
    st = path.stat()
    key = (st.st_mtime_ns, st.st_size)
    cached = _snapshots.get(str(path))
    if not cached or cached[0] != key:
        with _lock(path):
            cached = _snapshots[str(path)] = (key, json.dumps(build(path)).encode())
    return Response(cached[1], media_type="application/json")


class Query(BaseModel):
    cypher: str


@app.post("/api/papers/{arxiv}/query")
def run_query(arxiv: str, body: Query):
    """Cypher from the Explore console, on a read-only connection (Relate refuses writes), in a child
    process stopped after 20 seconds."""
    from .cypher import isolated
    q = body.cypher.strip()
    if not q:
        raise HTTPException(400, "Type a query first.")
    path = _path(arxiv)
    with _lock(path):
        return isolated(path, q[:20000], max_rows=500, labels=True)


class Question(BaseModel):
    question: str


@app.get("/api/model")
def model_route():
    """Which model Ask will use: Gemini through your key or your Google Cloud project, or none."""
    from .ask import connected
    return connected()


def _answers_file(arxiv: str, local: bool = False) -> Path:
    return STORE / "answers" / f"{arxiv.replace('/', '_')}{'.local' if local else ''}.json"


@app.get("/api/papers/{arxiv}/answers")
def answers(arxiv: str):
    """Answers Ask gave earlier, each with the Cypher it ran: the committed ones (asked with
    evals/save_answers.py) first, then any asked on this machine (git-ignored)."""
    out = []
    for local in (False, True):
        f = _answers_file(arxiv, local)
        if f.exists():
            out += [dict(a, local=local) for a in json.loads(f.read_text())]
    details = _read_details({k for a in out for q in a.get("reads") or [] for k in q})
    for a in out:
        a["read"] = _unique_reads(a.pop("reads", None) or [], details)
    return {"answers": out}


def _read_details(keys: set[str]) -> dict[str, dict]:
    """Each number an answer read ("arxiv|number id"), with what the page needs to show and link it."""
    by_paper: dict[str, list[str]] = defaultdict(list)
    for k in keys:
        a, i = k.split("|", 1)
        by_paper[a].append(i)
    out = {}
    for a, ids in by_paper.items():
        try:
            with Store(a) as s:
                for r in s.rows("""MATCH (n:Number)-[:OF]->(t:Table) WHERE n.id IN $ids
                                   RETURN n.id AS id, n.slug AS slug, t.number AS table, n.row AS row, n.column AS column,
                                          coalesce(n.changed, false) AS changed""", ids=ids):
                    out[f"{a}|{r['id']}"] = {"arxiv": a, **r}
        except HTTPException:
            continue
    return out


def _unique_reads(per_query: list[list[str]], details: dict[str, dict]) -> list[dict]:
    seen, out = set(), []
    for q in per_query:
        for k in q:
            if k in details and k not in seen:
                seen.add(k)
                out.append(details[k])
    return out


def _remember(arxiv: str, question: str, result: dict) -> None:
    """Keep every answer with the queries behind it and the numbers they read, on this machine only, and add it to
    the ledger store."""
    outputs = result.pop("outputs", None) or []
    if not result.get("answer"):
        return
    reads = []
    try:  # in its own process: it opens the paper's store (and the library's papers), which this one may hold open
        p = subprocess.run([sys.executable, "-m", "provenome.ledger", "reads", str(STORE), arxiv], cwd=ROOT,
                           input=json.dumps({"items": list(zip(result.get("queries", []), outputs))}),
                           capture_output=True, text=True, timeout=120)
        reads = json.loads(p.stdout) if p.returncode == 0 else []
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        pass
    result["read"] = unique(reads)
    f = _answers_file(arxiv, local=True)
    f.parent.mkdir(parents=True, exist_ok=True)
    kept = json.loads(f.read_text()) if f.exists() else []
    kept.insert(0, {"question": question, "answer": result["answer"], "queries": result.get("queries", []),
                    "model": result.get("model"), "asked": time.strftime("%Y-%m-%d", time.gmtime()), "reads": keys(reads)})
    f.write_text(json.dumps(kept[:50], indent=1))
    if HOSTED:  # on Cloud Run the CPU is off once no request is open, so rebuild before the answer is handed back
        _reledger()
    else:
        threading.Thread(target=_reledger, daemon=True).start()


def _todays_meter():
    from .spend import Meter
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if _spent["day"] != today:
        _spent.update(day=today, meter=Meter(cap=ASK_DAILY_EUR, label="Today's answers on this online copy"))
    return _spent["meter"]


def _question(arxiv: str, body: Question):
    """The store, the question and the meter to count it on, after the online copy's daily caps."""
    q = body.question.strip()[:2000]
    if not q:
        raise HTTPException(400, "Type a question first.")
    path = _path(arxiv)
    if HOSTED:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if _asked["day"] != today:
            _asked.update(day=today, n=0)
        if _asked["n"] >= ASK_DAILY:
            raise HTTPException(429, f"This online copy answers {ASK_DAILY} questions a day, and today's are used up. "
                                     "Every other page works, and Ask runs without a limit on your own machine (./run.sh).")
        meter = _todays_meter()
        try:
            from .spend import today_eur
            measured = today_eur(os.environ.get("PROVENOME_GCP_PROJECT", ""))
        except Exception:  # no reading, no spending
            raise HTTPException(503, "Ask is paused on this online copy: its cost meter could not be read. Every other "
                                     "page works, and Ask runs on your own machine (./run.sh).")
        if max(measured, meter.eur) >= ASK_DAILY_EUR:
            raise HTTPException(429, f"This online copy spends at most EUR {ASK_DAILY_EUR:.2f} a day on answers, and "
                                     "today's is used up. Every other page works, and Ask runs on your own machine (./run.sh).")
        _asked["n"] += 1
        return path, q, meter
    return path, q, None


@app.post("/api/papers/{arxiv}/ask")
def ask_paper(arxiv: str, body: Question):
    """The model answers from the store with read-only Cypher; the queries it ran come back too. One request for the
    whole answer: the site uses /asks instead, which also works behind a proxy that cuts requests at 60 seconds."""
    from .ask import ask
    from .spend import OverBudget
    path, q, meter = _question(arxiv, body)
    try:
        result = ask(path, _lock(path), q, meter=meter)
    except OverBudget as e:
        return {"error": f"Stopped to keep the cost down. {e}.", "queries": []}
    _remember(arxiv, q, result)
    return result


ASKS: dict[str, dict] = {}


@app.post("/api/papers/{arxiv}/asks")
def start_ask(arxiv: str, body: Question):
    """Start an answer in the background; follow it with GET /api/asks/{id}?since=&wait=."""
    from .ask import ask
    from .spend import OverBudget
    path, q, meter = _question(arxiv, body)
    job = {"id": uuid.uuid4().hex[:12], "arxiv": arxiv, "question": q, "status": "running", "started": time.time(), "v": 0}
    ASKS[job["id"]] = job

    def work():
        try:
            try:
                result = ask(path, _lock(path), q, meter=meter)
            except OverBudget as e:
                result = {"error": f"Stopped to keep the cost down. {e}.", "queries": []}
            _remember(arxiv, q, result)  # keeps answers only; drops what the queries returned before the page sees it
            job["result"], job["status"] = result, "done"
        except Exception as e:  # shown on the page
            job["status"], job["error"] = "failed", f"{type(e).__name__}: {e}"
        finally:
            _touch(job)

    threading.Thread(target=work, daemon=True).start()
    return job


@app.get("/api/asks/{ask_id}")
def ask_job(ask_id: str, since: int = -1, wait: float = 0):
    if ask_id not in ASKS:
        raise HTTPException(404, "No such answer")
    return _wait(ASKS[ask_id], since, wait)


# ------------------------------------------------------------------ jobs

class AddPaper(BaseModel):
    arxiv: str
    force: bool = False


JOBS: dict[str, dict] = {}
_moved = threading.Condition()


def _touch(job: dict) -> None:
    """A job moved on: count it, and wake the requests waiting for it."""
    with _moved:
        job["v"] = job.get("v", 0) + 1
        _moved.notify_all()


def _wait(job: dict, since: int, seconds: float) -> dict:
    """Hold the request until the job moves past `since`, or ends, or `seconds` pass (at most 25). The pages follow a
    job with these long polls: on Cloud Run the CPU is on only while a request is open, so an open poll is what keeps
    the work in the background running, and 25 seconds stays inside Firebase Hosting's 60-second limit."""
    deadline = time.time() + max(0.0, min(float(seconds), 25.0))
    with _moved:
        while job.get("v", 0) <= since and job["status"] == "running":
            left = deadline - time.time()
            if left <= 0:
                break
            _moved.wait(left)
    return job


@app.post("/api/papers")
def add_paper(body: AddPaper):
    try:
        arxiv = parse_id(body.arxiv)
    except ValueError as e:
        raise HTTPException(400, str(e))
    for j in JOBS.values():
        if j["arxiv"] == arxiv and j["status"] == "running":
            return j
    job = {"id": uuid.uuid4().hex[:12], "arxiv": arxiv, "status": "running", "started": time.time(), "v": 0,
           "stages": [{"key": k, "label": label, "status": "waiting", "detail": ""} for k, label in STAGES]}
    JOBS[job["id"]] = job
    if (STORE / f"{arxiv}.rl").exists() and not body.force:
        for st in job["stages"]:
            st["status"], st["detail"] = "done", "already in the library"
        job["status"] = "done"
        return job

    def progress(stage: str, status: str, detail: str):
        for st in job["stages"]:
            if st["key"] == stage:
                st["status"], st["detail"] = status, detail
        _touch(job)

    def work():
        try:
            job["result"] = ingest(arxiv, progress)
            _relink()
            job["status"] = "done"
        except Exception as e:  # report it on the page rather than in a log nobody reads
            job["status"], job["error"] = "failed", f"{type(e).__name__}: {e}"
            for st in job["stages"]:
                if st["status"] == "running":
                    st["status"] = "failed"
        finally:
            _touch(job)

    threading.Thread(target=work, daemon=True).start()
    return job


@app.get("/api/jobs/{job_id}")
def job(job_id: str, since: int = -1, wait: float = 0):
    if job_id not in JOBS:
        raise HTTPException(404, "No such job")
    return _wait(JOBS[job_id], since, wait)


# ------------------------------------------------------------------ the site

if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def site(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
