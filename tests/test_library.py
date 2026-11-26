"""The library store: the same result linked across papers, on the committed HyenaDNA and Caduceus stores."""

from pathlib import Path

import relate

from provenome.library import build, norm, paper_stores, usable

STORE = Path(__file__).resolve().parent.parent / "store"


def test_names_are_normalised():
    assert norm("Coding vs. Intergenomic") == norm("Coding vs Intergenomic") == "coding vs intergenomic"
    assert norm("HyenaDNA (436k)") == "hyenadna"
    assert not usable("ours") and not usable("12") and usable("hyenadna")


def test_hyenadna_and_caduceus_share_genomic_benchmarks(tmp_path):
    stores = [STORE / "2306.15794.rl", STORE / "2403.03234.rl"]
    out = build(stores=stores, out=tmp_path / "library.rl")
    assert out["papers"] == 2 and out["results"] == 14 and out["verdicts"] == {"different": 7}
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
