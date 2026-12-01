"""The ledger: every answer with the queries it ran and the numbers they read (store/answers -> store/ledger.rl)."""

import json
import shutil

import relate

from provenome import cypher, ledger
from provenome.pipeline import STORE

ID = "2306.15794"
QUERY = """MATCH (n:Number)-[:OF]->(t:Table {number: '4.1'}) WHERE n.row = 'Coding vs Intergenomic' AND n.column = 'HyenaDNA'
RETURN n.row AS row, n.column AS column, n.first AS first, n.last AS last"""


def test_reads_names_the_cell():
    out = cypher.run(str(STORE / f"{ID}.rl"), QUERY)
    [read] = ledger.reads(STORE, ID, [(QUERY, out)])
    assert [(n["row"], n["column"], n["changed"]) for n in read] == [("Coding vs Intergenomic", "HyenaDNA", True)]


def test_values_pick_the_right_column():
    # No column in the rows: 87.6 and 91.3 together point to HyenaDNA's cell, though the CNN's cell also printed 87.6.
    q = QUERY.replace("n.column AS column, ", "")
    [read] = ledger.reads(STORE, ID, [(q, cypher.run(str(STORE / f"{ID}.rl"), q))])
    assert [n["column"] for n in read] == ["HyenaDNA"]


def test_rows_cut_at_the_size_limit_still_count():
    out = cypher.run(str(STORE / f"{ID}.rl"), "MATCH (n:Number) WHERE n.changed RETURN n.row, n.column, n.first, n.last",
                     max_chars=900)
    assert len(ledger.rows_seen(out)) >= 5


def test_an_answer_given_before_a_later_version_is_flagged(tmp_path):
    # A made-up answer dated between v1 (27 Jun 2023) and v2 (14 Nov 2023), which read the cell v2 changed.
    shutil.copy(STORE / f"{ID}.rl", tmp_path / f"{ID}.rl")
    (tmp_path / "answers").mkdir()
    out = cypher.run(str(tmp_path / f"{ID}.rl"), QUERY)
    keys = ledger.keys(ledger.reads(tmp_path, ID, [(QUERY, out)]))
    (tmp_path / "answers" / f"{ID}.json").write_text(json.dumps([
        {"question": "What does HyenaDNA score on Coding vs Intergenomic?", "answer": "87.6", "queries": [QUERY],
         "model": "test", "asked": "2023-08-01", "reads": keys}]))
    built = ledger.build(tmp_path)
    assert built["answers"] == 1 and built["reads"] == 1
    conn = relate.connect(built["store"], read_only=True)
    try:
        stale = [dict(r) for r in conn.execute(ledger.STALE)]
    finally:
        conn.close()
    assert [(s["version_then"], s["value_then"], s["version_now"], s["value_now"]) for s in stale] == [("v1", "87.6 (+3.5)", "v2", "91.3")]
