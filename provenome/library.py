"""The library graph: one Relate store that links the same result across papers.

Each paper keeps its own store. `store/library.rl` is rebuilt from them (`python -m provenome link`,
after every paper added, and when the server starts if the set of papers changed). It holds only what
connects papers:

  (:Paper)                      every paper in the library
  (:Name {name})                a row or column label, normalised ("Coding vs. Intergenomic" -> "coding vs intergenomic")
  (:Result)-[:NAMED]->(:Name)   one result: a pair of names, such as a dataset and a method
  (:Report)-[:OF]->(:Result)    one paper's number for that result, with its value in every version
  (:Report)-[:IN]->(:Paper)
  (:Name)-[:METHOD_OF]->(:Paper)                 the paper that introduced a method
  (:Table)-[:IN]->(:Paper)      every table in every paper, with its caption and row and column names, under
                                a full-text index (BM25), so one Cypher statement can search and then traverse
  (:Report)-[:FROM]->(:Table)
  (:Report)-[:SAME_RESULT {verdict}]->(:Report)  another paper's report of a method's result, compared
                                                 with the method's own paper: "latest" (matches its
                                                 latest version), "earlier" (matches a value a later
                                                 version changed) or "different" (a value of its own)

A Result is stored only when two or more papers report it.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from pathlib import Path

import relate

from . import pipeline

NAME = "library.rl"
TOLERANCE = 0.051  # values printed to one decimal place, compared on the same scale

# Labels that say nothing about which result a number is.
GENERIC = {
    "ours", "our", "our method", "method", "model", "models", "baseline", "baselines", "average", "avg", "mean",
    "overall", "total", "all", "score", "scores", "accuracy", "acc", "result", "results", "value", "metric",
    "params", "parameters", "time", "speed", "size", "best", "default", "none", "n a", "std", "median", "sum",
    "train", "test", "dev", "val", "validation",
}


def norm(label: str | None) -> str:
    s = (label or "").lower()
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", s)     # sizes and notes in brackets: "HyenaDNA (436k)"
    s = re.sub(r"\\[a-z]+", " ", s)                 # stray LaTeX commands
    s = re.sub(r"\bvs\.?\b", "vs", s)
    s = re.sub(r"[^a-z0-9+]+", " ", s)
    return " ".join(s.split())


def usable(name: str) -> bool:
    return len(name) >= 3 and name not in GENERIC and bool(re.search(r"[a-z]", name))


def compact(name: str) -> str:
    """The form names are matched on: "Hyena DNA" and "HyenaDNA" are one name."""
    return name.replace(" ", "")


def candidates(label: str | None) -> list[str]:
    """A header and each of its levels: "HyenaDNA / 1.6M / 1" (model first) and "Histone markers / H3"
    (group first) both offer the level that names the model or the dataset."""
    parts = [label or ""] + ((label or "").split(" / ") if " / " in (label or "") else [])
    out: list[str] = []
    for part in parts:
        n = norm(part)
        if usable(n) and compact(n) not in {compact(o) for o in out}:
            out.append(n)
    return out


def library_path(store_dir: Path | None = None) -> Path:
    return (store_dir or pipeline.STORE) / NAME


def paper_stores(store_dir: Path | None = None) -> list[Path]:
    """Every paper's store: library.rl, ledger.rl and half-written temporary files are left out."""
    return sorted(p for p in (store_dir or pipeline.STORE).glob("*.rl")
                  if p.name not in (NAME, "ledger.rl") and not p.name.startswith("."))


def _read(path: Path) -> tuple[dict, list[dict], list[dict]]:
    conn = relate.connect(str(path), read_only=True)
    try:
        tables = [dict(r) for r in conn.execute("""
            MATCH (t:Table) OPTIONAL MATCH (n:Number)-[:OF]->(t)
            RETURN t.key AS key, t.number AS number, t.caption AS caption,
                   collect(DISTINCT n.row) AS rows, collect(DISTINCT n.column) AS columns, count(n) AS numbers""")]
        paper = dict(next(iter(conn.execute(
            "MATCH (p:Paper) RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method"))))
        rows = [dict(r) for r in conn.execute("""
            MATCH (n:Number)-[:OF]->(t:Table)
            MATCH (n)-[v:VALUE_IN]->(ver:Version) WHERE v.value IS NOT NULL
            WITH n, t, ver, v ORDER BY ver.n
            RETURN n.slug AS slug, n.row AS row, n.column AS column, n.ours AS ours, t.number AS table, t.key AS table_key,
                   collect(ver.name) AS versions, collect(v.value) AS values, collect(coalesce(v.text, '')) AS texts""")]
    finally:
        conn.close()
    return paper, rows, tables


def _scaled(groups: dict) -> None:
    """Put a result's reports on one scale: 0.904 and 90.4 are the same accuracy."""
    for reports in groups.values():
        big = any(abs(x) > 1.5 for r in reports for x in r["values"])
        for r in reports:
            r["scale"] = 100 if big and all(0 <= x <= 1 for x in r["values"]) else 1
            r["scaled"] = [round(x * r["scale"], 6) for x in r["values"]]


def decimals(text: str, scale: int = 1) -> int | None:
    """Decimal places a printed number carries, on the compared scale: "0.6360" at x100 carries 2."""
    m = re.search(r"\d+(?:\.(\d+))?", text or "")
    if not m:
        return None
    return max(0, len(m.group(1) or "") - (2 if scale == 100 else 0))


def _verdict(other: dict, home: dict) -> tuple[str, str]:
    """Compare another paper's latest value with every version of the method's own paper.

    A value counts as the source's only when it is equal at the source's precision and carries no more
    decimal places than the source printed: 0.6360 against 63.6, or 96.53 against 96.5, is a run of its own."""
    x = other["scaled"][-1]
    mine = decimals(other["texts"][-1], other["scale"])

    def same(i: int) -> bool:
        theirs = decimals(home["texts"][i], home["scale"])
        if mine is not None and theirs is not None and mine > theirs:
            return False
        return abs(x - home["scaled"][i]) <= TOLERANCE

    if same(len(home["scaled"]) - 1):
        return "latest", home["versions"][-1]
    for i, ver in enumerate(home["versions"][:-1]):
        if same(i):
            return "earlier", ver
    return "different", ""


def build(store_dir: Path | None = None, stores: list[Path] | None = None, out: Path | None = None) -> dict:
    """Read every paper's store and write the library store. Run it in its own process when a server has
    the paper stores open (Relate allows one connection per store per process)."""
    stores = paper_stores(store_dir) if stores is None else stores
    out = out or library_path(store_dir)
    papers, by_key, tables = [], defaultdict(list), []
    for path in stores:
        try:
            paper, rows, ts = _read(path)
        except Exception:
            continue
        for t in ts:
            tables.append({"id": f"{paper['arxiv']}:{t['key']}", "paper": paper["arxiv"], "key": t["key"],
                           "number": t["number"], "caption": t["caption"] or "", "numbers": t["numbers"],
                           "labels": " | ".join(x for x in (t["rows"] or []) + (t["columns"] or []) if x)})
        paper["method_name"] = compact(norm(paper.get("method")))
        papers.append(paper)
        for r in rows:
            base = {**r, "paper": paper["arxiv"], "id": f"{paper['arxiv']}:{r['slug']}", "first": r["values"][0],
                    "last": r["values"][-1], "table_id": f"{paper['arxiv']}:{r['table_key']}"}
            for a in candidates(r["row"]):
                for b in candidates(r["column"]):
                    if compact(a) == compact(b):
                        continue
                    pair = sorted((a, b), key=compact)
                    by_key[" | ".join(compact(x) for x in pair)].append({**base, "names": pair})

    # A result counts when at least two papers report it. A number joins at most one result: the one shared
    # by the most papers, then the most specific; within a paper the first cell for the pair stands.
    papers_of = {k: {r["paper"] for r in v} for k, v in by_key.items()}
    taken, shared = set(), {}
    for key in sorted((k for k, ps in papers_of.items() if len(ps) > 1), key=lambda k: (-len(papers_of[k]), -len(k), k)):
        one = {}
        for r in by_key[key]:
            if r["id"] not in taken:
                one.setdefault(r["paper"], r)
        if len(one) > 1:
            shared[key] = list(one.values())
            taken.update(r["id"] for r in one.values())
    _scaled(shared)

    method_home = {p["method_name"]: p["arxiv"] for p in papers if usable(p["method_name"])}
    names = sorted({compact(n) for reports in shared.values() for n in reports[0]["names"]})
    label = {compact(n): n for reports in shared.values() for n in reports[0]["names"]}
    links = []
    for key, reports in shared.items():
        home_paper = next((method_home[compact(n)] for n in reports[0]["names"] if compact(n) in method_home), None)
        home = next((r for r in reports if r["paper"] == home_paper), None)
        for r in reports:
            if home and r is not home:
                verdict, version = _verdict(r, home)
                links.append({"a": r["id"], "b": home["id"], "verdict": verdict, "version": version})

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".tmp-{os.getpid()}-{out.name}")
    if tmp.exists():
        tmp.unlink()
    conn = relate.connect(str(tmp))
    try:
        conn.execute("CREATE CONSTRAINT report_id IF NOT EXISTS FOR (r:Report) REQUIRE r.id IS UNIQUE")
        conn.execute("CREATE CONSTRAINT name_name IF NOT EXISTS FOR (n:Name) REQUIRE n.name IS UNIQUE")
        conn.execute("CREATE CONSTRAINT table_id IF NOT EXISTS FOR (t:Table) REQUIRE t.id IS UNIQUE")
        conn.execute("UNWIND $rows AS r CREATE (p:Paper) SET p = r",
                     {"rows": [{k: p[k] for k in ("arxiv", "title", "method")} for p in papers]})
        conn.execute("UNWIND $rows AS n CREATE (:Name {name: n.name, label: n.label})",
                     {"rows": [{"name": n, "label": label[n]} for n in names]})
        for i in range(0, len(tables), 500):
            conn.execute("UNWIND $rows AS t MATCH (p:Paper {arxiv: t.paper}) CREATE (x:Table)-[:IN]->(p) SET x = t",
                         {"rows": tables[i:i + 500]})
        conn.execute("CREATE FULLTEXT INDEX table_text IF NOT EXISTS FOR (t:Table) ON EACH [t.caption, t.labels]")
        conn.execute("UNWIND $rows AS r MATCH (n:Name {name: r.name}), (p:Paper {arxiv: r.arxiv}) CREATE (n)-[:METHOD_OF]->(p)",
                     {"rows": [{"name": n, "arxiv": a} for n, a in method_home.items() if n in set(names)]})
        results = [{"key": k, "a": compact(v[0]["names"][0]), "b": compact(v[0]["names"][1]), "papers": len(v)}
                   for k, v in shared.items()]
        conn.execute("""UNWIND $rows AS r CREATE (x:Result {key: r.key, papers: r.papers})
                        WITH x, r MATCH (a:Name {name: r.a}), (b:Name {name: r.b})
                        CREATE (x)-[:NAMED]->(a), (x)-[:NAMED]->(b)""", {"rows": results})
        reports = [{"key": k, "id": r["id"], "paper": r["paper"], "slug": r["slug"], "table": r["table"],
                    "row": r["row"], "column": r["column"], "ours": bool(r["ours"]), "versions": r["versions"],
                    "values": r["values"], "scaled": r["scaled"], "scale": r["scale"], "first": r["first"], "last": r["last"],
                    "table_id": r["table_id"]}
                   for k, v in shared.items() for r in v]
        for i in range(0, len(reports), 500):
            conn.execute("""UNWIND $rows AS r MATCH (x:Result {key: r.key}), (p:Paper {arxiv: r.paper})
                            CREATE (rep:Report)-[:OF]->(x) SET rep = r CREATE (rep)-[:IN]->(p)
                            WITH rep, r MATCH (t:Table {id: r.table_id}) CREATE (rep)-[:FROM]->(t)""",
                         {"rows": reports[i:i + 500]})
        conn.execute("""UNWIND $rows AS l MATCH (a:Report {id: l.a}), (b:Report {id: l.b})
                        CREATE (a)-[:SAME_RESULT {verdict: l.verdict, version: l.version}]->(b)""", {"rows": links})
        counts = {r["label"]: r["n"] for r in conn.execute("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")}
    finally:
        conn.close()
    os.replace(tmp, out)
    verdicts = defaultdict(int)
    for l in links:
        verdicts[l["verdict"]] += 1
    return {"papers": len(papers), "tables": len(tables), "results": len(shared), "reports": len(reports), "links": len(links),
            "verdicts": dict(verdicts), "counts": counts, "store": str(out)}


def current(store_dir: Path | None = None) -> bool:
    """True when the library store holds exactly the papers present."""
    stores, out = paper_stores(store_dir), library_path(store_dir)
    if not out.exists():
        return False
    try:
        conn = relate.connect(str(out), read_only=True)
        try:
            have = {r["a"] for r in conn.execute("MATCH (p:Paper) RETURN p.arxiv AS a")}
        finally:
            conn.close()
    except Exception:
        return False
    return have == {p.stem.replace("_", "/") for p in stores}


def fts_query(text: str) -> str:
    """What a person types, as a full-text query: each word matches its forms ("enhancers" finds "Enhancer types")."""
    words = re.findall(r"[A-Za-z0-9]+", text)
    out = []
    for w in words[:8]:
        stem = w[:-1] if len(w) > 4 and w.lower().endswith("s") else w
        out.append(f"{stem}*" if len(stem) > 2 else stem)
    return " ".join(out)


SEARCH = """MATCH (t:Table) SEARCH t IN (FULLTEXT INDEX table_text FOR $text LIMIT 25) SCORE AS score
MATCH (t)-[:IN]->(p:Paper)
OPTIONAL MATCH (r:Report)-[:FROM]->(t)
RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method, t.key AS key, t.number AS table,
       t.caption AS caption, t.numbers AS numbers, score, count(DISTINCT r) AS shared
ORDER BY score DESC"""
