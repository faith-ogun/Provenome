"""The store writer and every API endpoint, on a small synthetic paper (no network)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from provenome import api, pipeline
from provenome.graph import slug, write_store
from provenome.models import Cell, MatchedNumber, MatchedTable, ParsedTable


def _pt(version: str, cells: list[Cell], commented: bool = False) -> ParsedTable:
    return ParsedTable(version=version, key="tab:gb", label="tab:gb", number=None if commented else "4.1",
                       caption="GenomicBenchmarks Top-1 accuracy", file="tables/gb.tex", env="table", commented=commented,
                       header=sorted({c.column for c in cells}), rows=sorted({c.row for c in cells}), cells=cells)


def bundle() -> dict:
    v1 = [Cell("Coding", "CNN", "87.6", "87.6", 87.6), Cell("Coding", "HyenaDNA", "87.6 (+3.5)", "87.6 (+3.5)", 87.6, margin=3.5),
          Cell("Mouse", "CNN", "69.0", "69.0", 69.0), Cell("Mouse", "HyenaDNA", "84.3 (+15.3)", "84.3 (+15.3)", 84.3, margin=15.3)]
    v2 = [Cell("Coding", "CNN", "87.6", "87.6", 87.6), Cell("Coding", "HyenaDNA", "91.3", "91.3", 91.3),
          Cell("Mouse", "CNN", "69.0", "69.0", 69.0), Cell("Mouse", "HyenaDNA", "\\textbf{85.1}", "85.1", 85.1, bold=True)]
    draft = [Cell("Coding", "HyenaDNA", "91.1 (+3.5)", "91.1 (+3.5)", 91.1, margin=3.5)]
    t = MatchedTable(key="tab:gb", number="4.1", caption="GenomicBenchmarks Top-1 accuracy", lower_is_better=False,
                     versions={"v1": _pt("v1", v1), "v2": _pt("v2", v2)}, drafts={"v2": _pt("v2", draft, True)})
    for row in ("Coding", "Mouse"):
        for col in ("CNN", "HyenaDNA"):
            n = MatchedNumber(id=f"tab:gb|{row}|{col}", table="tab:gb", row=row, column=col,
                              values={v: next(c for c in cells if c.row == row and c.column == col) for v, cells in (("v1", v1), ("v2", v2))})
            if row == "Coding" and col == "HyenaDNA":
                n.drafts["v2"] = draft[0]
            t.numbers.append(n)
    from provenome import checks, claims
    cl = claims.extract("v1", "HyenaDNA surpasses SotA on all 2 datasets on average by +9 accuracy points.", [t])
    found = checks.run([t], cl, "HyenaDNA", ["v1", "v2"])
    return {
        "paper": {"arxiv": "0000.00001", "title": "HyenaDNA: test", "authors": ["A", "B"], "abstract": "x", "comments": "test",
                  "categories": ["cs.LG"], "method": "HyenaDNA", "ingested": "2026-11-25T00:00:00Z", "seconds": 1.0},
        "versions": [{"name": "v1", "n": 1, "date": "2023-06-27T20:46:34Z", "size": "1kb", "source": "tex", "abstract": "a", "tables": 1},
                     {"name": "v2", "n": 2, "date": "2023-11-14T07:09:04Z", "size": "1kb", "source": "tex", "abstract": "b", "tables": 1}],
        "tables": [t], "ours_columns": {"tab:gb": ["HyenaDNA"]}, "claims": cl, "checks": found,
        "repo": {"url": "https://github.com/x/y", "name": "x/y", "stars": 1},
        "commits": [{"sha": "a" * 40, "date": "2023-08-11T21:43:59Z", "author": "e", "message": "fix mcc", "files": ["src/a.py"]},
                    {"sha": "b" * 40, "date": "2023-06-26T06:40:33Z", "author": "e", "message": "first", "files": ["README.md"]}],
        "issues": [{"number": 37, "title": "Trouble reproducing", "state": "closed", "created": "2023-12-20T05:00:00Z", "closed": None,
                    "comments": 2, "url": "https://github.com/x/y/issues/37", "body": "Table 4.1", "reproduce": True,
                    "mentions": [("tab:gb", "names Table 4.1")]}],
        "checkpoints": [{"id": "o/ck", "kind": "model", "created": "2023-06-22T19:06:15.000Z", "modified": None, "sha": "s",
                         "license": "mit", "downloads": 1, "weights": [{"file": "w.ckpt", "size": 1, "sha256": "h"}],
                         "revisions": [{"sha": "r1", "date": "2023-08-13T07:04:19.000Z", "title": "Update README"}]}],
        "rebuilds": [{"id": "rb", "number": "tab:gb|Coding|HyenaDNA", "final": 90.46, "sd_final": 0.06, "best": 90.72, "sd_best": 0.11,
                      "epochs": 10, "machine": "M4", "date": "2026-11-24", "by": "test", "source": "test", "settings": "defaults",
                      "checkpoint": "o/ck", "commit": "aaaaaaa", "seeds": [{"seed": "1", "minutes": 1, "acc": [89.0, 90.5]}]}],
        "notes": [{"id": "n1", "title": "Validation is the test set", "text": "t", "source": "s", "author": "Reviewer", "verified": True,
                   "targets": [("Table", "key", "tab:gb")]}],
    }


@pytest.fixture(scope="module")
def client(tmp_path_factory) -> TestClient:
    store = tmp_path_factory.mktemp("store")
    b = bundle()
    counts = write_store(store / "0000.00001.rl", b)
    assert counts["Number"] == 4 and counts["relationships"] > 10
    api.STORE = store
    pipeline.STORE = store
    return TestClient(api.app)


def test_checks_found_on_synthetic_paper():
    found = bundle()["checks"]
    kinds = {c["kind"] for c in found}
    assert {"margin", "claim", "draft", "changed"} <= kinds


def test_endpoints(client: TestClient):
    assert client.get("/api/papers").json()["papers"][0]["changed"] == 2
    o = client.get("/api/papers/0000.00001").json()
    assert o["counts"]["commits_between"] == 1 and o["counts"]["reproduce"] == 1 and o["headline"]["row"] == "Coding"
    t = client.get("/api/papers/0000.00001/tables").json()["tables"][0]
    assert t["number"] == "4.1" and len(t["numbers"]) == 4
    d = client.get(f"/api/papers/0000.00001/numbers/{slug('tab:gb|Coding|HyenaDNA')}").json()
    assert [v["value"] for v in d["values"]] == [87.6, 91.3]
    assert d["drafts"][0]["value"] == 91.1 and len(d["commits"]) == 1 and d["issues"][0]["number"] == 37
    assert d["rebuild"]["rebuild"]["seeds"][0]["acc"] == [89.0, 90.5] and d["notes"][0]["title"].startswith("Validation")
    assert any(c["kind"] == "margin" for c in d["checks"]) and d["cypher"]
    ev = client.get("/api/papers/0000.00001/timeline").json()["events"]
    assert {e["kind"] for e in ev} == {"paper", "code", "checkpoint", "issue", "rebuild"}
    ch = client.get("/api/papers/0000.00001/checks").json()["checks"]
    assert ch[0]["check"]["severity"] == "fail"
    g = client.get(f"/api/papers/0000.00001/graph?slug={slug('tab:gb|Coding|HyenaDNA')}").json()
    assert {e["label"] for e in g["near"]} >= {"Table", "Version", "Check", "Rebuild"}
    assert {e["label"] for e in g["via_table"]} >= {"Claim", "Issue", "Note"}


def test_explore(client: TestClient):
    """The Explore page: the store's shape, every example query, and a console that cannot write."""
    s = client.get("/api/papers/0000.00001/schema").json()
    assert s["file"] == "store/0000.00001.rl" and s["nodes"] == sum(x["n"] for x in s["labels"]) > 0
    assert {"Number", "Table", "Version"} <= {x["label"] for x in s["labels"]}
    assert any(x["source"] == "Number" and x["rel"] == "VALUE_IN" for x in s["links"])
    assert "row" in next(x for x in s["labels"] if x["label"] == "Number")["properties"]
    for e in s["examples"]:
        r = client.post("/api/papers/0000.00001/query", json={"cypher": e["cypher"]}).json()
        assert "error" not in r, (e["title"], r)
    r = client.post("/api/papers/0000.00001/query", json={"cypher": "MATCH (n:Number) RETURN n LIMIT 1"}).json()
    assert r["columns"] == ["n"] and r["rows"][0]["n"]["_labels"] == ["Number"]
    w = client.post("/api/papers/0000.00001/query", json={"cypher": "CREATE (:Number {row: 'x'})"}).json()
    assert "read-only" in w["error"]
    # Every query a panel shows runs as shown, so "Run in Explore" works.
    d = client.get(f"/api/papers/0000.00001/numbers/{slug('tab:gb|Coding|HyenaDNA')}").json()
    for q in d["cypher"]:
        assert "$" not in q and "error" not in client.post("/api/papers/0000.00001/query", json={"cypher": q}).json(), q


def test_percentage_margin_is_not_a_finding():
    """LoRA's latency table prints "1482.0 (+2.2%)" against a baseline row: a relative change, not a gap in the row."""
    from provenome import checks
    cells = [Cell("Fine-Tune/LoRA", "32 / 512", "1449.4", "1449.4", 1449.4),
             Cell("Adapter", "32 / 512", "1482.0 (+2.2%)", "1482.0 (+2.2%)", 1482.0, margin=2.2),
             Cell("Adapter", "1 / 128", "23.9 (+20.7%)", "23.9 (+20.7%)", 23.9, margin=20.7)]
    t = MatchedTable(key="tab:lat", number="1", caption="Inference latency in milliseconds", lower_is_better=True,
                     versions={"v1": _pt("v1", cells)})
    assert not [c for c in checks.run([t], [], "LoRA", ["v1"]) if c["kind"] == "margin"]
    assert [c for c in bundle()["checks"] if c["kind"] == "margin"]  # the absolute margin in HyenaDNA still fails


def test_census(client: TestClient):
    """The Census page reads census/results.json (committed) and marks the papers already in the library."""
    c = client.get("/api/census").json()
    assert c["all"]["papers"] == 93 and c["all"]["comparable_with_changes"] <= c["all"]["comparable"]
    assert {"iclr2024-oral", "dna"} <= set(c["by_group"]) and c["library"]["results"] > 0
    assert c["in_library"] == ["0000.00001"]


def test_hosted_copy(client: TestClient, monkeypatch):
    """Online (PROVENOME_HOSTED=1): no indexing, and Ask stops at the daily cap before any model is called."""
    from provenome import api
    monkeypatch.setattr(api, "HOSTED", True)
    monkeypatch.setattr(api, "ASK_DAILY", 0)
    assert "Disallow: /" in client.get("/robots.txt").text
    assert client.get("/api/papers").headers["x-robots-tag"] == "noindex, nofollow"
    r = client.post("/api/papers/0000.00001/ask", json={"question": "Which value changed?"})
    assert r.status_code == 429 and "a day" in r.json()["detail"]
    r = client.post("/api/papers/0000.00001/asks", json={"question": "Which value changed?"})
    assert r.status_code == 429


def test_hosted_ask_stops_at_a_measured_euro_figure(client: TestClient, monkeypatch):
    """Online, Ask also stops once Google's meter shows the day's euros spent, and stays off if the meter cannot be read."""
    from provenome import api, spend
    monkeypatch.setattr(api, "HOSTED", True)
    monkeypatch.setattr(api, "ASK_DAILY", 1000)
    monkeypatch.setattr(spend, "today_eur", lambda project, max_age=60: api.ASK_DAILY_EUR + 0.01)
    r = client.post("/api/papers/0000.00001/asks", json={"question": "Which value changed?"})
    assert r.status_code == 429 and "EUR" in r.json()["detail"]

    def unreadable(project, max_age=60):
        raise RuntimeError("no permission")
    monkeypatch.setattr(spend, "today_eur", unreadable)
    r = client.post("/api/papers/0000.00001/asks", json={"question": "Which value changed?"})
    assert r.status_code == 503 and "meter" in r.json()["detail"]


def test_ask_job_is_followed_in_steps(client: TestClient, monkeypatch):
    """The site's Ask starts a job and follows it with long polls, so no request lasts more than 25 seconds."""
    import threading
    from provenome import api, ask as ask_module
    gate = threading.Event()

    def fake_ask(path, lock, question, meter=None):
        gate.wait(5)
        return {"answer": "", "queries": ["MATCH (n:Number) RETURN count(n)"], "model": "test"}

    monkeypatch.setattr(ask_module, "ask", fake_ask)
    job = client.post("/api/papers/0000.00001/asks", json={"question": "How many numbers?"}).json()
    assert job["status"] == "running"
    waiting = client.get(f"/api/asks/{job['id']}?since={job['v']}&wait=0.3").json()
    assert waiting["status"] == "running"  # nothing moved: the poll came back after its wait
    gate.set()
    done = client.get(f"/api/asks/{job['id']}?since={job['v']}&wait=10").json()
    assert done["status"] == "done" and done["result"]["model"] == "test" and done["v"] > job["v"]
    assert client.get("/api/asks/nope").status_code == 404


def test_census_library_opens_like_a_store(client: TestClient):
    """The 93-paper census's library store (census/library.rl, committed) opens in Explore as 'census'."""
    s = client.get("/api/papers/census/schema").json()
    assert s["nodes"] > 3000 and "Result" in {x["label"] for x in s["labels"]}
    q = client.post("/api/papers/census/query", json={"cypher": "MATCH (p:Paper) RETURN count(p) AS n"}).json()
    assert q["rows"] == [{"n": 93}]
