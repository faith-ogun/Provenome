"""The library store: the same result linked across papers, on the committed HyenaDNA and Caduceus stores."""

from pathlib import Path

import relate

from provenome.library import build, norm, paper_stores, usable

STORE = Path(__file__).resolve().parent.parent / "store"


def test_names_are_normalised():
    from provenome.library import candidates, compact
    assert norm("Coding vs. Intergenomic") == norm("Coding vs Intergenomic") == "coding vs intergenomic"
    assert norm("HyenaDNA (436k)") == "hyenadna" and compact(norm("Hyena DNA (1.6M)")) == "hyenadna"
    assert "hyenadna" in candidates("HyenaDNA / 1.6M / 1") and "h3k4me3" in candidates("Histone markers / H3k4me3")
    assert not usable("ours") and not usable("12") and usable("hyenadna")


def test_hyenadna_and_caduceus_share_genomic_benchmarks(tmp_path):
    stores = [STORE / "2306.15794.rl", STORE / "2403.03234.rl"]
    out = build(stores=stores, out=tmp_path / "library.rl")
    # 7 GenomicBenchmarks datasets (HyenaDNA Table 4.1, Caduceus Table 1) for CNN and HyenaDNA, and 11 Nucleotide
    # Transformer tasks for HyenaDNA (Table 4.2 against Caduceus Table 2, whose headers put the group first).
    assert out["papers"] == 2 and out["results"] == 25 and out["verdicts"] == {"different": 18}
    conn = relate.connect(str(tmp_path / "library.rl"), read_only=True)
    try:
        r = next(iter(conn.execute("""
            MATCH (c:Report)-[s:SAME_RESULT]->(h:Report)-[:IN]->(:Paper {arxiv: '2306.15794'}), (c)-[:IN]->(:Paper {arxiv: '2403.03234'})
            WHERE h.row = 'Coding vs Intergenomic'
            RETURN c.last AS caduceus, c.scale AS scale, h.values AS hyena, s.verdict AS verdict""")))
    finally:
        conn.close()
    # Caduceus prints 0.904 for its own run of HyenaDNA; HyenaDNA printed 87.6 in v1 and 91.3 in v2.
    assert (r["caduceus"], r["scale"], list(r["hyena"]), r["verdict"]) == (0.904, 100, [87.6, 91.3], "different")


def test_library_is_not_a_paper():
    assert all(p.name != "library.rl" for p in paper_stores(STORE))


def test_search_then_traverse(tmp_path):
    """Relate's full-text index finds tables by caption or row names; the same statement follows them to shared results."""
    from provenome.library import SEARCH, fts_query
    build(stores=[STORE / "2306.15794.rl", STORE / "2403.03234.rl"], out=tmp_path / "library.rl")
    conn = relate.connect(str(tmp_path / "library.rl"), read_only=True)
    try:
        rows = [dict(r) for r in conn.execute(SEARCH, {"text": fts_query("enhancers")})]
    finally:
        conn.close()
    assert fts_query("enhancers") == "enhancer*"
    assert {r["arxiv"] for r in rows} == {"2306.15794", "2403.03234"}
    assert any(r["arxiv"] == "2306.15794" and r["table"] == "4.1" and r["shared"] == 14 for r in rows)


def test_ask_reads_the_library_store():
    """Ask's third tool queries store/library.rl beside the paper's store, and its queries are shown as library ones."""
    import json
    import threading
    from provenome.ask import _Session
    from provenome.library import build
    build(STORE)  # the library store beside the committed paper stores
    s = _Session(STORE / "2306.15794.rl", threading.Lock())
    out = json.loads(s.run_library("MATCH (r:Report {paper: '2306.15794'})<-[:SAME_RESULT]-(o:Report) RETURN count(o) AS n"))
    assert out["rows"][0]["n"] > 0 and s.queries[-1].startswith("// library store")
