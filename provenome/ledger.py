"""The ledger: every answer Ask has given, kept as a graph with the queries behind it and the numbers they read.

`store/ledger.rl` is rebuilt from the saved answers (`store/answers/<id>.json`, committed, and `<id>.local.json`,
asked on this machine) and the paper stores, when the server starts and after every answer. It holds:

  (:Paper {arxiv, title, method})
  (:Version {arxiv, name, date})-[:OF]->(:Paper)
  (:Answer {id, arxiv, question, text, model, asked, seconds, saved})-[:ABOUT]->(:Paper)
  (:Answer)-[:RAN {step}]->(:Query {id, cypher, store})
  (:Query)-[:READ]->(:Number {key, arxiv, slug, table, row, column, first, last, changed, has_draft})
  (:Number)-[:IN]->(:Paper)
  (:Number)-[:VALUE_IN {value, text}]->(:Version)
  (:Answer)-[:AS_OF]->(:Version)   the paper's latest version on the day the answer was given

A query READ a number when one of the rows it returned (the rows the model saw) names the number's row and either
its column or one of its values; a row returned from the library store counts for the paper it names. So the ledger
answers: which answers relied on this number, and which answers were given before a version that changed a number
they read.
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import relate

from . import pipeline
from .library import paper_stores

NAME = "ledger.rl"
LIBRARY_PREFIX = "// library store\n"


def ledger_path(store_dir: Path | None = None) -> Path:
    return (store_dir or pipeline.STORE) / NAME


def _rows(conn, q: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(q, params)]


def paper_numbers(path: Path) -> tuple[dict, list[dict], list[dict]]:
    """A paper's metadata, its versions, and every number with its value in each version."""
    conn = relate.connect(str(path), read_only=True)
    try:
        paper = _rows(conn, "MATCH (p:Paper) RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method")[0]
        versions = _rows(conn, "MATCH (v:Version) RETURN v.name AS name, v.date AS date, v.n AS n ORDER BY v.n")
        numbers = _rows(conn, """
            MATCH (n:Number)-[:OF]->(t:Table)
            OPTIONAL MATCH (n)-[v:VALUE_IN]->(ver:Version)
            WITH n, t, ver, v ORDER BY ver.n
            RETURN n.id AS id, n.slug AS slug, t.number AS table, n.row AS row, n.column AS column, n.first AS first,
                   n.last AS last, coalesce(n.changed, false) AS changed, coalesce(n.has_draft, false) AS has_draft,
                   collect(ver.name) AS versions, collect(v.value) AS values, collect(v.text) AS texts""")
    finally:
        conn.close()
    for v in versions:
        v["date"] = str(v["date"])[:10] if v.get("date") else None
    for n in numbers:
        n["arxiv"] = paper["arxiv"]
        n["key"] = f"{paper['arxiv']}|{n['id']}"
    return paper, versions, numbers


# ------------------------------------------------------------------ which numbers a query read

def _norm(s) -> str:
    return " ".join(str(s).lower().split())


def _cells(v, strings: set, floats: list, nodes: list) -> None:
    if isinstance(v, dict):
        if "Number" in (v.get("_labels") or []) and v.get("id"):
            nodes.append(v["id"])
        for x in v.values():
            _cells(x, strings, floats, nodes)
    elif isinstance(v, list):
        for x in v:
            _cells(x, strings, floats, nodes)
    elif isinstance(v, bool) or v is None:
        return
    elif isinstance(v, (int, float)):
        floats.append(float(v))
        strings.add(_norm(v))
    else:
        s = _norm(v)
        strings.add(s)
        try:
            floats.append(float(s.replace(",", "")))
        except ValueError:
            pass


def rows_seen(output: str | dict) -> list[dict]:
    """The rows a query's output holds. Outputs longer than the model's limit were cut mid-way, so the rows that
    arrived whole are read one by one."""
    if isinstance(output, dict):
        return output.get("rows") or []
    try:
        data = json.loads(output)
        return data.get("rows") or [] if isinstance(data, dict) else []
    except json.JSONDecodeError:
        pass
    start = output.find('"rows": [')
    if start < 0:
        return []
    i, dec, rows = start + len('"rows": ['), json.JSONDecoder(), []
    while i < len(output):
        try:
            row, i = dec.raw_decode(output, i)
        except json.JSONDecodeError:
            break
        rows.append(row)
        while i < len(output) and output[i] in ", ":
            i += 1
    return [r for r in rows if isinstance(r, dict)]


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


class Matcher:
    """Finds the numbers named in a query's result rows, for one paper and (through the library) the papers its
    shared results come from."""

    def __init__(self, numbers: list[dict]):
        self.by_row: dict[str, list[dict]] = defaultdict(list)
        self.by_id = {}
        for n in numbers:
            self.by_row[_norm(n["row"])].append(n)
            self.by_id[(n["arxiv"], n["id"])] = n

    def read(self, output: str | dict, papers: set[str] | None = None) -> list[dict]:
        """The numbers a query's output names: each row's row name with its column or one of its values."""
        found: dict[str, dict] = {}
        for row in rows_seen(output):
            strings, floats, nodes = set(), [], []
            _cells(row, strings, floats, nodes)
            named = {a for a in (papers or set()) if _norm(a) in strings}
            for nid in nodes:
                for (a, i), n in self.by_id.items():
                    if i == nid and (not papers or a in papers):
                        found[n["key"]] = n
            for s in strings:
                # Every cell with this row name is a candidate; the best-supported ones count: the column named
                # outright, else the most of its values (87.6 and 91.3 pick HyenaDNA's cell over the CNN's 87.6).
                scored = []
                for n in self.by_row.get(s, ()):
                    if (named and n["arxiv"] not in named) or (papers is not None and n["arxiv"] not in papers):
                        continue
                    hits = {round(v, 9) for v in n["values"] if v is not None and any(_close(v, f) for f in floats)}
                    hits |= {_norm(t) for t in n["texts"] if t and _norm(t) in strings}
                    score = (10 if _norm(n["column"]) in strings else 0) + len(hits) \
                        + (0.5 if _norm(n["table"]) in strings else 0)
                    if score >= 1:
                        scored.append((score, n))
                best = max((sc for sc, _ in scored), default=0)
                for sc, n in scored:
                    if sc == best:
                        found[n["key"]] = n
        return list(found.values())


def reads(store_dir: Path, arxiv: str, items: list[tuple[str, str | dict]]) -> list[list[dict]]:
    """For each (cypher, output) an answer ran, the numbers that output named. Paper queries are matched against
    the paper's own numbers; library queries against every paper the library links it to."""
    stores = {p.stem.replace("_", "/"): p for p in paper_stores(store_dir)}
    cache: dict[str, list[dict]] = {}

    def numbers(a: str) -> list[dict]:
        if a not in cache:
            cache[a] = paper_numbers(stores[a])[2] if a in stores else []
        return cache[a]

    own = Matcher(numbers(arxiv))
    everyone = None
    out = []
    for cypher, output in items:
        if cypher.startswith(LIBRARY_PREFIX):
            if everyone is None:
                everyone = Matcher([n for a in stores for n in numbers(a)])
            out.append(_brief(everyone.read(output, set(stores))))
        else:
            out.append(_brief(own.read(output)))
    return out


def _brief(ns: list[dict]) -> list[dict]:
    return [{"arxiv": n["arxiv"], "id": n["id"], "slug": n["slug"], "table": n["table"], "row": n["row"],
             "column": n["column"], "changed": n["changed"]} for n in sorted(ns, key=lambda n: (n["arxiv"], str(n["table"]), n["row"], n["column"]))]


# ------------------------------------------------------------------ the ledger store

def answer_files(store_dir: Path) -> list[Path]:
    return sorted((store_dir / "answers").glob("*.json"))


def _answers(store_dir: Path) -> list[dict]:
    out = []
    for f in answer_files(store_dir):
        local = f.name.endswith(".local.json")
        arxiv = f.name.removesuffix(".local.json").removesuffix(".json").replace("_", "/")
        try:
            kept = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        for i, a in enumerate(kept):
            out.append({**a, "arxiv": arxiv, "saved": not local, "id": f"{arxiv}:{'local' if local else 'saved'}:{i}"})
    return out


def build(store_dir: Path | None = None, out: Path | None = None) -> dict:
    """Write the ledger store from the saved answers and the paper stores. Run it in its own process when a server
    has the paper stores open (Relate allows one connection per store per process)."""
    store_dir = store_dir or pipeline.STORE
    out = out or ledger_path(store_dir)
    answers = _answers(store_dir)
    stores = {p.stem.replace("_", "/"): p for p in paper_stores(store_dir)}
    wanted = {a["arxiv"] for a in answers} | {k.split("|", 1)[0] for a in answers for q in a.get("reads") or [] for k in q}
    papers, versions, numbers = [], [], {}
    for arxiv in sorted(wanted & set(stores)):
        paper, vs, ns = paper_numbers(stores[arxiv])
        papers.append(paper)
        versions += [{**v, "arxiv": arxiv, "id": f"{arxiv}:{v['name']}"} for v in vs]
        numbers.update({n["key"]: n for n in ns})
    answers = [a for a in answers if a["arxiv"] in stores]

    queries, ran, read, used = [], [], [], set()
    for a in answers:
        rs = a.get("reads") or []
        for step, cypher in enumerate(a.get("queries") or []):
            qid = f"{a['id']}:{step}"
            library = cypher.startswith(LIBRARY_PREFIX)
            queries.append({"id": qid, "cypher": cypher.removeprefix(LIBRARY_PREFIX), "store": "library" if library else a["arxiv"]})
            ran.append({"a": a["id"], "q": qid, "step": step + 1})
            for key in (rs[step] if step < len(rs) else []):
                if key in numbers:
                    read.append({"q": qid, "n": key})
                    used.add(key)
    nums = [numbers[k] for k in sorted(used)]
    values = [{"n": n["key"], "v": f"{n['arxiv']}:{ver}", "value": val, "text": txt}
              for n in nums for ver, val, txt in zip(n["versions"], n["values"], n["texts"]) if ver]
    as_of = []
    for a in answers:
        asked = (a.get("asked") or "")[:10]
        before = [v for v in versions if v["arxiv"] == a["arxiv"] and v["date"] and v["date"] <= asked]
        if before:
            as_of.append({"a": a["id"], "v": before[-1]["id"]})

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".tmp-{os.getpid()}-{out.name}")
    if tmp.exists():
        tmp.unlink()
    conn = relate.connect(str(tmp))
    try:
        conn.execute("CREATE CONSTRAINT answer_id IF NOT EXISTS FOR (a:Answer) REQUIRE a.id IS UNIQUE")
        conn.execute("CREATE CONSTRAINT query_id IF NOT EXISTS FOR (q:Query) REQUIRE q.id IS UNIQUE")
        conn.execute("CREATE CONSTRAINT number_key IF NOT EXISTS FOR (n:Number) REQUIRE n.key IS UNIQUE")
        conn.execute("UNWIND $rows AS r CREATE (p:Paper) SET p = r", {"rows": papers})
        conn.execute("""UNWIND $rows AS r MATCH (p:Paper {arxiv: r.arxiv})
                        CREATE (v:Version {id: r.id, arxiv: r.arxiv, name: r.name, date: r.date})-[:OF]->(p)""",
                     {"rows": versions})
        conn.execute("""UNWIND $rows AS r MATCH (p:Paper {arxiv: r.arxiv})
                        CREATE (a:Answer {id: r.id, arxiv: r.arxiv, question: r.question, text: r.text, model: r.model,
                                          asked: r.asked, seconds: r.seconds, saved: r.saved})-[:ABOUT]->(p)""",
                     {"rows": [{"id": a["id"], "arxiv": a["arxiv"], "question": a.get("question", ""),
                                "text": a.get("answer", ""), "model": a.get("model") or "", "asked": (a.get("asked") or "")[:10],
                                "seconds": a.get("seconds"), "saved": a["saved"]} for a in answers]})
        conn.execute("UNWIND $rows AS r CREATE (q:Query) SET q = r", {"rows": queries})
        conn.execute("""UNWIND $rows AS r MATCH (a:Answer {id: r.a}), (q:Query {id: r.q})
                        CREATE (a)-[:RAN {step: r.step}]->(q)""", {"rows": ran})
        conn.execute("""UNWIND $rows AS r MATCH (p:Paper {arxiv: r.arxiv})
                        CREATE (n:Number {key: r.key, arxiv: r.arxiv, id: r.id, slug: r.slug, table: r.table, row: r.row,
                                          column: r.column, first: r.first, last: r.last, changed: r.changed,
                                          has_draft: r.has_draft})-[:IN]->(p)""", {"rows": nums})
        conn.execute("""UNWIND $rows AS r MATCH (n:Number {key: r.n}), (v:Version {id: r.v})
                        CREATE (n)-[:VALUE_IN {value: r.value, text: r.text}]->(v)""", {"rows": values})
        conn.execute("""UNWIND $rows AS r MATCH (q:Query {id: r.q}), (n:Number {key: r.n})
                        CREATE (q)-[:READ]->(n)""", {"rows": read})
        conn.execute("""UNWIND $rows AS r MATCH (a:Answer {id: r.a}), (v:Version {id: r.v})
                        CREATE (a)-[:AS_OF]->(v)""", {"rows": as_of})
        counts = {r["label"]: r["n"] for r in conn.execute("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")}
    finally:
        conn.close()
    os.replace(tmp, out)
    return {"answers": len(answers), "queries": len(queries), "numbers": len(nums), "reads": len(read),
            "counts": counts, "store": str(out)}


def keys(per_query: list[list[dict]]) -> list[list[str]]:
    """What the answer files keep: for each query, the numbers it read as "arxiv|number id"."""
    return [[f"{n['arxiv']}|{n['id']}" for n in q] for q in per_query]


def unique(per_query: list[list[dict]]) -> list[dict]:
    seen, out = set(), []
    for q in per_query:
        for n in q:
            k = (n["arxiv"], n["id"])
            if k not in seen:
                seen.add(k)
                out.append(n)
    return out


def backfill(store_dir: Path | None = None) -> int:
    """Work out the numbers read by every saved answer that has no record of them yet, by running its queries again
    exactly as the model ran them (the same row and size limits). Returns how many answers were filled in."""
    import threading

    from .ask import _Session

    store_dir = store_dir or pipeline.STORE
    filled = 0
    for f in answer_files(store_dir):
        arxiv = f.name.removesuffix(".local.json").removesuffix(".json").replace("_", "/")
        path = store_dir / f"{arxiv.replace('/', '_')}.rl"
        if not path.exists():
            continue
        kept = json.loads(f.read_text())
        changed = False
        for a in kept:
            if "reads" in a or not a.get("queries"):
                continue
            s = _Session(path, threading.Lock())
            items = []
            for q in a["queries"]:
                library = q.startswith(LIBRARY_PREFIX)
                items.append((q, s._run(q.removeprefix(LIBRARY_PREFIX), store_dir / "library.rl" if library else None)))
            a["reads"] = keys(reads(store_dir, arxiv, items))
            changed, filled = True, filled + 1
        if changed:
            f.write_text(json.dumps(kept, indent=1))
    return filled


# Answers given before a version that changed a number they read: what to ask again after a paper is updated.
STALE = """MATCH (a:Answer)-[:AS_OF]->(asked:Version)-[:OF]->(p:Paper),
      (a)-[:RAN]->(:Query)-[:READ]->(n:Number)-[then:VALUE_IN]->(asked),
      (n)-[now:VALUE_IN]->(later:Version)-[:OF]->(p)
WHERE later.date > asked.date AND abs(now.value - then.value) > 1e-9
RETURN DISTINCT a.question AS question, a.asked AS asked, n.row AS row, n.column AS column,
       asked.name AS version_then, then.text AS value_then, later.name AS version_now, now.text AS value_now
ORDER BY asked, row"""


def main(argv: list[str] | None = None) -> int:
    """`python -m provenome.ledger reads <store_dir> <arxiv>` reads {"items": [[cypher, output], ...]} on stdin and
    prints the numbers each output read; `python -m provenome.ledger build [store_dir]` writes the ledger store."""
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "reads":
        items = json.loads(sys.stdin.read())["items"]
        print(json.dumps(reads(Path(argv[1]), argv[2], [tuple(i) for i in items]), ensure_ascii=False))
        return 0
    if argv and argv[0] == "backfill":
        print(f"{backfill(Path(argv[1]) if len(argv) > 1 else None)} answers filled in")
        return 0
    if argv and argv[0] == "build":
        print(json.dumps(build(Path(argv[1]) if len(argv) > 1 else None)))
        return 0
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
