"""Writes one paper's graph into a single-file Relate store.

The store is written to a temporary file and renamed into place when complete, so a reader
never opens a half-written store, and Relate's one-writer rule is never in the way.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import relate

from .models import MatchedTable

SCHEMA = [
    "CREATE CONSTRAINT number_id IF NOT EXISTS FOR (n:Number) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT number_slug IF NOT EXISTS FOR (n:Number) REQUIRE n.slug IS UNIQUE",
    "CREATE CONSTRAINT version_name IF NOT EXISTS FOR (v:Version) REQUIRE v.name IS UNIQUE",
    "CREATE CONSTRAINT table_key IF NOT EXISTS FOR (t:Table) REQUIRE t.key IS UNIQUE",
    "CREATE CONSTRAINT commit_sha IF NOT EXISTS FOR (c:Commit) REQUIRE c.sha IS UNIQUE",
    "CREATE INDEX commit_date IF NOT EXISTS FOR (c:Commit) ON (c.date)",
]


def slug(number_id: str) -> str:
    return hashlib.sha1(number_id.encode()).hexdigest()[:10]


def _batch(conn, query: str, rows: list[dict], size: int = 500) -> None:
    for i in range(0, len(rows), size):
        part = rows[i:i + size]
        if part:
            conn.execute(query, {"rows": part})


def write_store(path: Path, b: dict) -> dict:
    """b is the bundle built by pipeline.ingest. Returns counts of what was written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".tmp-{os.getpid()}-{path.name}")
    if tmp.exists():
        tmp.unlink()
    conn = relate.connect(str(tmp))
    try:
        for s in SCHEMA:
            conn.execute(s)
        _write(conn, b)
        counts = {r["label"]: r["n"] for r in conn.execute("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")}
        counts["relationships"] = next(iter(conn.execute("MATCH ()-[r]->() RETURN count(r) AS n")))["n"]
    finally:
        conn.close()
    os.replace(tmp, path)
    return counts


def _write(conn, b: dict) -> None:
    p = b["paper"]
    conn.execute("CREATE (p:Paper) SET p = $p", {"p": p})

    conn.execute("UNWIND $rows AS r MATCH (p:Paper) CREATE (v:Version)-[:OF]->(p) SET v = r", {"rows": b["versions"]})

    tables: list[MatchedTable] = b["tables"]
    order: list[str] = [v["name"] for v in b["versions"]]
    trow, tin, tdraft, nrow, vin, din = [], [], [], [], [], []
    for t in tables:
        latest = t.versions[[v for v in order if v in t.versions][-1]] if t.versions else None
        trow.append({"key": t.key, "number": t.number, "caption": t.caption, "lower_is_better": t.lower_is_better,
                     "file": latest.file if latest else None, "printed": bool(t.versions),
                     "header": latest.header if latest else [], "rows": len(latest.rows) if latest else 0})
        for v, pt in t.versions.items():
            tin.append({"t": t.key, "v": v, "number": pt.number, "caption": pt.caption, "file": pt.file,
                        "env": pt.env, "header": pt.header, "rows": len(pt.rows)})
        for v, pt in t.drafts.items():
            tdraft.append({"t": t.key, "v": v, "caption": pt.caption, "file": pt.file, "header": pt.header})
        for n in t.numbers:
            printed = [v for v in order if v in n.values and n.values[v].value is not None]
            vals = [n.values[v].value for v in printed]
            nrow.append({"id": n.id, "slug": slug(n.id), "table": t.key, "row": n.row, "column": n.column,
                         "ours": n.column in b.get("ours_columns", {}).get(t.key, []),
                         "versions": printed, "first": vals[0] if vals else None, "last": vals[-1] if vals else None,
                         "changed": len({round(x, 4) for x in vals}) > 1, "has_draft": bool(n.drafts),
                         "position": len(nrow)})
            for v, c in n.values.items():
                vin.append({"n": n.id, "v": v, "value": c.value, "raw": c.raw if c.raw.strip() != c.text else None, "text": c.text, "bold": c.bold,
                            "underline": c.underline, "margin": c.margin, "pm": c.pm})
            for v, c in n.drafts.items():
                din.append({"n": n.id, "v": v, "value": c.value, "raw": c.raw if c.raw.strip() != c.text else None, "text": c.text, "margin": c.margin,
                            "file": t.drafts[v].file if v in t.drafts else None})
    _batch(conn, "UNWIND $rows AS r CREATE (t:Table) SET t = r", trow)
    _batch(conn, "UNWIND $rows AS r MATCH (t:Table {key: r.t}), (v:Version {name: r.v}) "
                 "CREATE (t)-[:IN {number: r.number, caption: r.caption, file: r.file, env: r.env, header: r.header, rows: r.rows}]->(v)", tin)
    _batch(conn, "UNWIND $rows AS r MATCH (t:Table {key: r.t}), (v:Version {name: r.v}) "
                 "CREATE (t)-[:DRAFT_IN {caption: r.caption, file: r.file, header: r.header}]->(v)", tdraft)
    _batch(conn, "UNWIND $rows AS r MATCH (t:Table {key: r.table}) CREATE (n:Number)-[:OF]->(t) SET n = r", nrow)
    _batch(conn, "UNWIND $rows AS r MATCH (n:Number {id: r.n}), (v:Version {name: r.v}) "
                 "CREATE (n)-[:VALUE_IN {value: r.value, raw: r.raw, text: r.text, bold: r.bold, underline: r.underline, margin: r.margin, pm: r.pm}]->(v)", vin)
    _batch(conn, "UNWIND $rows AS r MATCH (n:Number {id: r.n}), (v:Version {name: r.v}) "
                 "CREATE (n)-[:DRAFT_IN {value: r.value, raw: r.raw, text: r.text, margin: r.margin, file: r.file}]->(v)", din)

    _batch(conn, "UNWIND $rows AS r MATCH (v:Version {name: r.version}) CREATE (c:Claim)-[:IN]->(v) SET c = r",
           [{k: c[k] for k in ("id", "version", "kind", "n", "m", "phrase", "text", "points")} for c in b["claims"]])
    _batch(conn, "UNWIND $rows AS r MATCH (c:Claim {id: r.c}), (t:Table {key: r.t}) CREATE (c)-[:CITES]->(t)",
           [{"c": c["id"], "t": c["table"]} for c in b["claims"] if c.get("table")])

    repo = b.get("repo")
    if repo:
        conn.execute("MATCH (p:Paper) CREATE (r:Repo)-[:CODE_FOR]->(p) SET r = $r", {"r": repo})
        _batch(conn, "UNWIND $rows AS r MATCH (repo:Repo) CREATE (c:Commit)-[:IN]->(repo) SET c = r",
               [{k: c[k] for k in ("sha", "date", "author", "message")} | {"short": c["sha"][:7], "files_touched": len(c["files"])}
                for c in b["commits"]])
        files = sorted({f for c in b["commits"] for f in c["files"][:60]})
        _batch(conn, "UNWIND $rows AS r CREATE (:File {path: r})", files)
        _batch(conn, "UNWIND $rows AS r MATCH (c:Commit {sha: r.sha}), (f:File {path: r.f}) CREATE (c)-[:TOUCHES]->(f)",
               [{"sha": c["sha"], "f": f} for c in b["commits"] for f in c["files"][:60]])
        _batch(conn, "UNWIND $rows AS r MATCH (repo:Repo) CREATE (i:Issue)-[:IN]->(repo) SET i = r",
               [{k: i[k] for k in ("number", "title", "state", "created", "closed", "comments", "url", "reproduce")}
                | {"excerpt": i["body"][:600]} for i in b["issues"]])
        _batch(conn, "UNWIND $rows AS r MATCH (i:Issue {number: r.i}), (t:Table {key: r.t}) CREATE (i)-[:MENTIONS {how: r.how}]->(t)",
               [{"i": i["number"], "t": t, "how": how} for i in b["issues"] for t, how in i.get("mentions", [])])
        for ck in b["checkpoints"]:
            row = {k: ck[k] for k in ("id", "kind", "created", "modified", "sha", "license", "downloads")}
            row["weights"] = [f"{w['file']} | {w['size']} | {w['sha256']}" for w in ck["weights"]]
            row["revisions"] = len(ck["revisions"])
            conn.execute("MATCH (repo:Repo) CREATE (k:Checkpoint)-[:LINKED_FROM]->(repo) SET k = $r", {"r": row})
            if ck["revisions"]:
                conn.execute("UNWIND $rows AS r MATCH (k:Checkpoint {id: $id}) "
                             "CREATE (k)-[:REVISION]->(:Revision {sha: r.sha, date: r.date, title: r.title})",
                             {"rows": ck["revisions"], "id": ck["id"]})

    for ch in b["checks"]:
        conn.execute("MATCH (v:Version {name: $v}) CREATE (c:Check)-[:IN]->(v) SET c = $c",
                     {"v": ch["version"], "c": {k: ch[k] for k in ("id", "kind", "severity", "version", "title", "detail")}})
        if ch["numbers"]:
            conn.execute("UNWIND $ids AS nid MATCH (c:Check {id: $id}), (n:Number {id: nid}) CREATE (c)-[:FLAGS]->(n)",
                         {"ids": sorted(set(ch["numbers"])), "id": ch["id"]})
        if ch["claims"]:
            conn.execute("UNWIND $ids AS cid MATCH (c:Check {id: $id}), (cl:Claim {id: cid}) CREATE (c)-[:FLAGS]->(cl)",
                         {"ids": ch["claims"], "id": ch["id"]})
        if ch["tables"]:
            conn.execute("UNWIND $ids AS tk MATCH (c:Check {id: $id}), (t:Table {key: tk}) CREATE (c)-[:ABOUT]->(t)",
                         {"ids": sorted(set(ch["tables"])), "id": ch["id"]})

    for rb in b.get("rebuilds", []):
        row = {k: rb[k] for k in ("id", "final", "best", "sd_final", "sd_best", "epochs", "machine", "date", "by", "source", "settings")}
        row["seeds"] = json.dumps(rb["seeds"])
        conn.execute("MATCH (n:Number {id: $n}) CREATE (r:Rebuild)-[:REBUILDS]->(n) SET r = $r", {"n": rb["number"], "r": row})
        if rb.get("checkpoint"):
            conn.execute("MATCH (r:Rebuild {id: $id}), (k:Checkpoint {id: $k}) CREATE (r)-[:USED]->(k)", {"id": rb["id"], "k": rb["checkpoint"]})
        if rb.get("commit"):
            conn.execute("MATCH (r:Rebuild {id: $id}), (c:Commit) WHERE c.sha STARTS WITH $sha CREATE (r)-[:USED]->(c)",
                         {"id": rb["id"], "sha": rb["commit"]})
    for note in b.get("notes", []):
        conn.execute("CREATE (n:Note) SET n = $n", {"n": {k: note[k] for k in ("id", "title", "text", "source", "author", "verified")}})
        for target in note.get("targets", []):
            label, key, val = target
            conn.execute(f"MATCH (n:Note {{id: $id}}), (x:{label} {{{key}: $val}}) CREATE (n)-[:ABOUT]->(x)", {"id": note["id"], "val": val})
