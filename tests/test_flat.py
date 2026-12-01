"""The plain-search comparison: the same facts as the HyenaDNA store holds, as text a keyword search can find."""

import json
from pathlib import Path

from provenome.flat import Search, documents

STORE = Path(__file__).resolve().parent.parent / "store"


def test_every_fact_becomes_a_document_and_search_finds_it():
    docs = documents(STORE / "2306.15794.rl")
    kinds = {d["kind"] for d in docs}
    assert {"number", "table", "commit", "issue", "check", "version"} <= kinds
    hits = json.loads(Search(docs).search("Coding vs Intergenomic HyenaDNA 4.1", 5))["hits"]
    assert any("Table 4.1, row Coding vs Intergenomic, column HyenaDNA: printed v1 87.6" in h for h in hits)
    assert any("91.1" in h for h in hits)  # the commented-out draft travels with the number
