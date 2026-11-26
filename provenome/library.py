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


def library_path(store_dir: Path | None = None) -> Path:
    return (store_dir or pipeline.STORE) / NAME


def paper_stores(store_dir: Path | None = None) -> list[Path]:
    """Every paper's store: library.rl and half-written temporary files are left out."""
    return sorted(p for p in (store_dir or pipeline.STORE).glob("*.rl") if p.name != NAME and not p.name.startswith("."))


def _read(path: Path) -> tuple[dict, list[dict]]:
    conn = relate.connect(str(path), read_only=True)
    try:
        paper = dict(next(iter(conn.execute(
            "MATCH (p:Paper) RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method"))))
        rows = [dict(r) for r in conn.execute("""
            MATCH (n:Number)-[:OF]->(t:Table)
            MATCH (n)-[v:VALUE_IN]->(ver:Version) WHERE v.value IS NOT NULL
            WITH n, t, ver, v ORDER BY ver.n
            RETURN n.slug AS slug, n.row AS row, n.column AS column, n.ours AS ours, t.number AS table,
                   collect(ver.name) AS versions, collect(v.value) AS values""")]
    finally:
        conn.close()
    return paper, rows


def _scaled(groups: dict) -> None:
    """Put a result's reports on one scale: 0.904 and 90.4 are the same accuracy."""
    for reports in groups.values():
        big = any(abs(x) > 1.5 for r in reports for x in r["values"])
        for r in reports:
            r["scale"] = 100 if big and all(0 <= x <= 1 for x in r["values"]) else 1
            r["scaled"] = [round(x * r["scale"], 6) for x in r["values"]]


def _verdict(other: dict, home: dict) -> tuple[str, str]:
    """Compare another paper's latest value with every version of the method's own paper."""
    x = other["scaled"][-1]
    if abs(x - home["scaled"][-1]) <= TOLERANCE:
        return "latest", home["versions"][-1]
    for ver, val in zip(home["versions"][:-1], home["scaled"][:-1]):
        if abs(x - val) <= TOLERANCE:
            return "earlier", ver
    return "different", ""


def build(store_dir: Path | None = None, stores: list[Path] | None = None, out: Path | None = None) -> dict:
    """Read every paper's store and write the library store. Run it in its own process when a server has
    the paper stores open (Relate allows one connection per store per process)."""
    stores = paper_stores(store_dir) if stores is None else stores
    out = out or library_path(store_dir)
    papers, by_key = [], defaultdict(list)
    for path in stores:
        try:
            paper, rows = _read(path)
        except Exception:
            continue
        paper["method_name"] = norm(paper.get("method"))
        papers.append(paper)
        for r in rows:
            a, b = norm(r["row"]), norm(r["column"])
            if a == b or not (usable(a) and usable(b)):
                continue
            key = " | ".join(sorted((a, b)))
            by_key[key].append({**r, "paper": paper["arxiv"], "names": sorted((a, b)),
                                "id": f"{paper['arxiv']}:{r['slug']}", "first": r["values"][0], "last": r["values"][-1]})

    # A result counts when at least two papers report it; within one paper keep its first cell for the pair.
    shared = {}
    for key, reports in by_key.items():
        one = {}
        for r in reports:
            one.setdefault(r["paper"], r)
        if len(one) > 1:
            shared[key] = list(one.values())
    _scaled(shared)

    method_home = {p["method_name"]: p["arxiv"] for p in papers if usable(p["method_name"])}
    names = sorted({n for reports in shared.values() for n in reports[0]["names"]})
    links = []
    for key, reports in shared.items():
        home_paper = next((method_home[n] for n in reports[0]["names"] if n in method_home), None)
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
        conn.execute("UNWIND $rows AS r CREATE (p:Paper) SET p = r",
                     {"rows": [{k: p[k] for k in ("arxiv", "title", "method")} for p in papers]})
        conn.execute("UNWIND $rows AS n CREATE (:Name {name: n})", {"rows": names})
        conn.execute("UNWIND $rows AS r MATCH (n:Name {name: r.name}), (p:Paper {arxiv: r.arxiv}) CREATE (n)-[:METHOD_OF]->(p)",
                     {"rows": [{"name": n, "arxiv": a} for n, a in method_home.items() if n in set(names)]})
        results = [{"key": k, "a": v[0]["names"][0], "b": v[0]["names"][1], "papers": len(v)} for k, v in shared.items()]
        conn.execute("""UNWIND $rows AS r CREATE (x:Result {key: r.key, papers: r.papers})
                        WITH x, r MATCH (a:Name {name: r.a}), (b:Name {name: r.b})
                        CREATE (x)-[:NAMED]->(a), (x)-[:NAMED]->(b)""", {"rows": results})
        reports = [{"key": k, "id": r["id"], "paper": r["paper"], "slug": r["slug"], "table": r["table"],
                    "row": r["row"], "column": r["column"], "ours": bool(r["ours"]), "versions": r["versions"],
                    "values": r["values"], "scaled": r["scaled"], "scale": r["scale"], "first": r["first"], "last": r["last"]}
                   for k, v in shared.items() for r in v]
        for i in range(0, len(reports), 500):
            conn.execute("""UNWIND $rows AS r MATCH (x:Result {key: r.key}), (p:Paper {arxiv: r.paper})
                            CREATE (rep:Report)-[:OF]->(x) SET rep = r CREATE (rep)-[:IN]->(p)""",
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
    return {"papers": len(papers), "results": len(shared), "reports": len(reports), "links": len(links),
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
