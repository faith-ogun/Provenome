"""Recall on HyenaDNA: the pipeline, run on arXiv 2306.15794, must rediscover what was checked by hand
against both arXiv versions and the code (evidence/hyenadna/README.md). Needs the network the first time (sources are cached in .cache/ afterwards).

Run:  .venv/bin/python -m pytest tests/test_hyenadna.py -q
"""

from __future__ import annotations

from pathlib import Path

import pytest
import relate

from provenome.pipeline import ingest

ID = "2306.15794"


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    out = ingest(ID, progress=lambda *a: None, store_dir=tmp_path_factory.mktemp("store"))
    conn = relate.connect(out["store"], read_only=True)
    yield conn
    conn.close()


def q(conn, cypher, **p):
    return [dict(r) for r in conn.execute(cypher, p)]


def hyena(conn, table_number):
    return q(conn, """
        MATCH (n:Number)-[:OF]->(t:Table)-[i:IN]->(:Version {name: 'v2'}) WHERE i.number = $num AND n.column CONTAINS 'HyenaDNA'
        OPTIONAL MATCH (n)-[a:VALUE_IN]->(:Version {name: 'v1'})
        OPTIONAL MATCH (n)-[b:VALUE_IN]->(:Version {name: 'v2'})
        RETURN n.row AS row, a.value AS v1, b.value AS v2""", num=table_number)


def test_versions(db):
    assert [r["name"] for r in q(db, "MATCH (v:Version) RETURN v.name AS name ORDER BY v.n")] == ["v1", "v2"]


def test_table_41_changes(db):
    rows = hyena(db, "4.1")
    assert len(rows) == 8
    changed = {r["row"] for r in rows if r["v1"] is not None and abs(r["v1"] - r["v2"]) > 1e-9}
    assert changed == {"Mouse Enhancers", "Coding vs Intergenomic", "Human vs Worm", "Human Enhancers Cohn"}


def test_table_42_changes(db):
    rows = hyena(db, "4.2")
    assert len(rows) == 18
    changed = [r for r in rows if r["v1"] is not None and abs(r["v1"] - r["v2"]) > 1e-9]
    new = [r for r in rows if r["v1"] is None]
    assert len(changed) == 14 and [r["row"] for r in new] == ["Splice all"]


def test_hidden_draft(db):
    rows = q(db, """MATCH (n:Number)-[d:DRAFT_IN]->(:Version {name: 'v2'})
                    WHERE n.row = 'Coding vs Intergenomic' AND n.column CONTAINS 'HyenaDNA' RETURN d.value AS value""")
    assert rows and rows[0]["value"] == pytest.approx(91.1)


def test_checks(db):
    kinds = {(r["kind"], r["version"], r["severity"]) for r in q(db, "MATCH (c:Check) RETURN c.kind AS kind, c.version AS version, c.severity AS severity")}
    assert ("margin", "v1", "fail") in kinds          # 87.6 (+3.5)
    assert ("claim", "v1", "fail") in kinds           # best on all 8
    assert ("two-values", "v2", "warn") in kinds      # GPT in Table 4.1 against Table A.4
    assert ("draft", "v2", "warn") in kinds           # 91.1 hidden, 91.3 printed


def test_code(db):
    between = q(db, """MATCH (a:Version {name: 'v1'}), (b:Version {name: 'v2'}), (c:Commit)
                       WHERE a.date < c.date < b.date RETURN c.short AS sha""")
    assert {"0a3d1c9", "7a65a1e", "2cd788b", "1c22069", "99fa94c"} <= {r["sha"] for r in between}
    issues = {r["n"] for r in q(db, "MATCH (i:Issue)-[:MENTIONS]->(:Table) RETURN DISTINCT i.number AS n")}
    assert {37, 38, 59, 65} <= issues
    assert q(db, "MATCH (k:Checkpoint {id: 'LongSafari/hyenadna-tiny-1k-seqlen'}) RETURN k.created AS c")


def test_attachments(db):
    rb = q(db, "MATCH (r:Rebuild)-[:REBUILDS]->(n:Number) RETURN n.row AS row ORDER BY row")
    assert [r["row"] for r in rb] == ["Coding vs Intergenomic", "Human Enhancers Cohn"]
    assert len(q(db, "MATCH (n:Note)-[:ABOUT]->() RETURN DISTINCT n.id AS id")) >= 8
