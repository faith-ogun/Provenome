"""Relate's WebAssembly build answers like the server.

The Explore page can load a store into Relate inside the browser tab (web/src/relate/engine.ts) and run its queries
there. These tests run the same engine under Node and check that every example and evaluation query on every store,
and every query the HyenaDNA pages run, returns the same rows in the same order as relate-db does in Python.
They need Node and the site's packages (npm --prefix web ci); without them they are skipped.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from provenome import api
from provenome.cypher import run
from provenome.explore import examples
from provenome.snapshot import build

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
STORE = ROOT / "store"
# The committed papers, the library and the ledger: every store the evaluation asks about, plus the ledger.
STORES = sorted({q.get("store", q.get("paper")) for q in json.loads((ROOT / "evals" / "questions.json").read_text())["questions"]}
                | {"ledger"})

pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (WEB / "node_modules" / "@relate" / "relate-wasm").exists(),
    reason="needs Node and the site's packages: npm --prefix web ci")


def in_browser(path: Path, queries: list[str], tmp_path: Path) -> dict:
    snapshot = tmp_path / f"{path.stem}.json"
    snapshot.write_text(json.dumps(build(path)))
    p = subprocess.run(["node", str(WEB / "scripts" / "relate-wasm.mjs"), str(snapshot)], input=json.dumps(queries),
                       capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stderr[-3000:]
    return json.loads(p.stdout)


def on_server(path: Path, query: str) -> dict:
    return json.loads(run(str(path), query, max_rows=10**9, labels=True, max_chars=10**12))


def same_answers(path: Path, queries: list[str], tmp_path: Path) -> None:
    out = in_browser(path, queries, tmp_path)
    for query, got in zip(queries, out["results"], strict=True):
        want = on_server(path, query)
        assert "error" not in want, (query, want)
        assert got.get("error") is None, (query, got["error"])
        assert got["rows"] == want["rows"], query


@pytest.mark.parametrize("store", STORES)
def test_store_loads_whole(store, tmp_path):
    path = STORE / f"{store}.rl"
    if not path.exists():
        pytest.skip(f"{path.name} is built when the server starts")
    snap = build(path)
    out = in_browser(path, ["MATCH (n) RETURN count(n) AS n", "MATCH ()-[r]->() RETURN count(r) AS n",
                            "SHOW CONSTRAINTS YIELD name RETURN name ORDER BY name",
                            "SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name ORDER BY name"], tmp_path)
    nodes, rels, constraints, indexes = out["results"]
    assert nodes["rows"] == [{"n": snap["nodes"]}]
    assert rels["rows"] == [{"n": snap["relationships"]}]
    assert constraints["rows"] == on_server(path, "SHOW CONSTRAINTS YIELD name RETURN name ORDER BY name")["rows"]
    assert indexes["rows"] == on_server(path, "SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name ORDER BY name")["rows"]


@pytest.mark.parametrize("store", STORES)
def test_explore_queries_answer_the_same(store, tmp_path):
    if not (STORE / f"{store}.rl").exists():
        pytest.skip(f"{store}.rl is built when the server starts")
    queries = [e["cypher"] for e in examples(store)]
    if not queries:
        pytest.skip("no examples")
    same_answers(STORE / f"{store}.rl", queries, tmp_path)


def test_hyenadna_pages_answer_the_same(tmp_path):
    """Every query the HyenaDNA pages run on its store (they come back with each response, parameters written in)."""
    client = TestClient(api.app)
    arxiv = "2306.15794"
    overview = client.get(f"/api/papers/{arxiv}").json()
    slug = overview["headline"]["slug"]
    queries: list[str] = []
    for route in ("", "/tables", f"/numbers/{slug}", "/timeline", "/checks", f"/graph?slug={slug}", "/schema"):
        r = client.get(f"/api/papers/{arxiv}{route}")
        assert r.status_code == 200, route
        queries += r.json()["cypher"]
    assert len(queries) > 20
    same_answers(STORE / f"{arxiv}.rl", list(dict.fromkeys(queries)), tmp_path)
