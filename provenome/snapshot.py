"""A store as a load script for Relate's WebAssembly build, so the Explore page can query it in the browser tab.

Relate's browser build (`@relate/relate-wasm`) opens in-memory databases and browser storage, not a `.rl` file, so
the page loads the same graph from this script: the store's constraints and indexes, then every node by label and
every relationship by type, in batches of Cypher with parameters. Each batch's parameters are kept as a JSON string,
so a value stored as 1.0 arrives as a float, as it is in the file, and query results match the server's.

  python -m provenome.snapshot store/2306.15794.rl > /tmp/2306.15794.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import relate

KEY = "_provenome_load"   # a temporary property that pairs a relationship with its two nodes while loading
BATCH = 1500


def _cypher_name(s: str) -> str:
    return s if s.replace("_", "").isalnum() and not s[0].isdigit() else "`" + s.replace("`", "``") + "`"


def _schema(conn) -> list[str]:
    """The store's constraints and indexes, as the statements that create them."""
    out = []
    for c in conn.execute("SHOW CONSTRAINTS"):
        c = dict(c)
        if c.get("type") == "NODE_PROPERTY_UNIQUENESS" and len(c["labelsOrTypes"] or []) == 1 and len(c["properties"] or []) == 1:
            out.append(f"CREATE CONSTRAINT {_cypher_name(c['name'])} IF NOT EXISTS FOR (n:{_cypher_name(c['labelsOrTypes'][0])}) "
                       f"REQUIRE n.{_cypher_name(c['properties'][0])} IS UNIQUE")
    for i in conn.execute("SHOW INDEXES"):
        i = dict(i)
        if i.get("owningConstraint") or i.get("entityType") != "NODE" or not i.get("labelsOrTypes"):
            continue
        label, props = _cypher_name(i["labelsOrTypes"][0]), [f"n.{_cypher_name(p)}" for p in i["properties"]]
        if i["type"] == "RANGE":
            out.append(f"CREATE INDEX {_cypher_name(i['name'])} IF NOT EXISTS FOR (n:{label}) ON ({', '.join(props)})")
        elif i["type"] == "FULLTEXT":
            out.append(f"CREATE FULLTEXT INDEX {_cypher_name(i['name'])} IF NOT EXISTS FOR (n:{label}) ON EACH [{', '.join(props)}]")
    return out


def _runs(items: list[dict], key) -> list[tuple]:
    """Consecutive items with the same key, in batches of at most BATCH."""
    out: list[tuple] = []
    for item in items:
        k = key(item)
        if out and out[-1][0] == k and len(out[-1][1]) < BATCH:
            out[-1][1].append(item)
        else:
            out.append((k, [item]))
    return out


def _value(v):
    if isinstance(v, (list, tuple)):
        return [_value(x) for x in v]
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def build(path: Path | str) -> dict:
    """Everything the browser needs to rebuild the store: the steps to run in order, and what to expect."""
    path = Path(path)
    conn = relate.connect(str(path), read_only=True)
    try:
        schema = _schema(conn)
        node_list, label_of = [], {}
        for r in conn.execute("MATCH (n) RETURN n ORDER BY id(n)"):
            n = r["n"]
            label_of[n.id] = list(n.labels)[0]
            node_list.append({"i": n.id, "label": label_of[n.id], "p": {k: _value(v) for k, v in dict(n).items()}})
        rel_list = []
        for r in conn.execute("MATCH (a)-[r]->(b) RETURN id(a) AS a, r, id(b) AS b ORDER BY id(r)"):
            rel = r["r"]
            rel_list.append({"a": r["a"], "b": r["b"], "key": (rel.type, label_of[r["a"]], label_of[r["b"]]),
                             "p": {k: _value(v) for k, v in dict(rel).items()}})
    finally:
        conn.close()

    steps: list[dict] = [{"cypher": s} for s in schema]
    nodes = sorted(set(label_of.values()))
    for label in nodes:
        steps.append({"cypher": f"CREATE INDEX {KEY}_{label} IF NOT EXISTS FOR (n:{_cypher_name(label)}) ON (n.{KEY})"})
    # Nodes and relationships go in in the file's own order, so they get the same ids in the tab and a query without
    # ORDER BY returns its rows in the same order as on the server.
    for label, rows in _runs(node_list, lambda n: n["label"]):
        steps.append({"cypher": f"UNWIND $rows AS r CREATE (n:{_cypher_name(label)}) SET n = r.p, n.{KEY} = r.i",
                      "params": json.dumps({"rows": [{"i": n["i"], "p": n["p"]} for n in rows]}), "nodes": len(rows)})
    for (rtype, la, lb), rows in _runs(rel_list, lambda r: r["key"]):
        steps.append({"cypher": f"UNWIND $rows AS r MATCH (a:{_cypher_name(la)} {{{KEY}: r.a}}) "
                                f"MATCH (b:{_cypher_name(lb)} {{{KEY}: r.b}}) "
                                f"CREATE (a)-[x:{_cypher_name(rtype)}]->(b) SET x = r.p",
                      "params": json.dumps({"rows": [{"a": r["a"], "b": r["b"], "p": r["p"]} for r in rows]}),
                      "relationships": len(rows)})
    for label in nodes:
        steps.append({"cypher": f"DROP INDEX {KEY}_{label} IF EXISTS"})
    steps.append({"cypher": f"MATCH (n) REMOVE n.{KEY}"})
    return {
        "store": path.stem, "file": f"store/{path.name}", "bytes": path.stat().st_size,
        "relate": getattr(relate, "__version__", None),
        "nodes": len(node_list), "relationships": len(rel_list), "steps": steps,
    }


if __name__ == "__main__":
    sys.stdout.write(json.dumps(build(sys.argv[1])))
