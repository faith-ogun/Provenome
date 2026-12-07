"""The evaluation's answer key and grader, without calling any model."""

from __future__ import annotations

import json
from pathlib import Path

from provenome.evaluate import EVALS, grade


def test_question_set_is_well_formed():
    qs = json.loads((EVALS / "questions.json").read_text())["questions"]
    assert len(qs) >= 25 and len({q["id"] for q in qs}) == len(qs)
    by_id = {q["id"]: q for q in qs}
    assert by_id["2306.15794:changed-cell"]["answer"] == [87.6, 91.3]
    assert by_id["2306.15794:hidden-draft"]["answer"] == 91.1
    assert all(q["cypher"].startswith("MATCH") for q in qs)


def test_grades_numbers_and_lists():
    assert grade({"type": "number", "answer": 38}, "There were 38 commits.\nFINAL: 38")
    assert not grade({"type": "number", "answer": 38}, "FINAL: 37")
    assert grade({"type": "numbers", "answer": [87.6, 91.3]}, "FINAL: 87.6, 91.3")
    assert not grade({"type": "numbers", "answer": [87.6, 91.3]}, "FINAL: 91.3")


def test_grades_dates_and_hashes():
    assert grade({"type": "date", "answer": "2023-06-22"}, "FINAL: 2023-06-22")
    assert grade({"type": "hash", "answer": "80b682a"}, "FINAL: `80b682a`")
    assert not grade({"type": "hash", "answer": "80b682a"}, "FINAL: 0a3d1c9")


def test_unknown_is_wrong():
    assert not grade({"type": "number", "answer": 0}, "FINAL: unknown")
    assert not grade({"type": "number", "answer": 0}, "I am not sure.")


def test_library_questions_answer_from_the_library_store(tmp_path):
    """The questions about other papers: each Cypher, run on a library built from the committed stores, gives its answer."""
    import subprocess
    import relate
    from provenome.library import build, paper_stores
    from provenome.pipeline import STORE
    qs = [q for q in json.loads((EVALS / "questions.json").read_text())["questions"] if q.get("store") == "library"]
    assert len(qs) >= 4
    tracked = set(subprocess.run(["git", "ls-files", "store/*.rl"], cwd=STORE.parent, capture_output=True, text=True).stdout.split())
    build(stores=[p for p in paper_stores(STORE) if f"store/{p.name}" in tracked], out=tmp_path / "library.rl")
    conn = relate.connect(str(tmp_path / "library.rl"), read_only=True)
    try:
        for q in qs:
            got = list(dict(next(iter(conn.execute(q["cypher"], q["params"])))).values())[0]
            assert abs(float(got) - float(q["answer"])) < 0.051, (q["id"], got, q["answer"])
    finally:
        conn.close()


def test_results_page_shows_each_models_latest_full_run():
    """RESULTS.md lists every model's latest three-way run side by side; budget runs are left out."""
    from provenome.evaluate import _full_runs, _markdown
    runs = _full_runs()
    assert runs and all(r.get("budget") is None and "search" in r["score"] for r in runs)
    assert len({r["route"].split(" on ")[0] for r in runs}) == len(runs)
    row = {"id": "2210.05958:changed-count", "question": "q", "expected": 33,
           "alone": {"correct": False, "final": "unknown", "queries": 0},
           "search": {"correct": True, "final": "33", "queries": 9},
           "with_store": {"correct": True, "final": "33", "queries": 4}}
    two = [{"when": "2026-12-01T00:00:00Z", "route": f"{m} on Google Cloud", "n": 1, "results": [row]}
           for m in ("gemini-4-neon", "gemini-4-hydrogen")]
    page = _markdown(two)
    for m in ("gemini-4-neon", "gemini-4-hydrogen"):
        assert f"| {m} with the Provenome store | 1 of 1 |" in page and f"## Every answer: {m}" in page


def test_cost_estimate_starts_with_the_costly_questions():
    """--estimate 3 takes the largest commit count and changed-number count first, from different papers."""
    from provenome.evaluate import _spread
    qs = json.loads((EVALS / "questions.json").read_text())["questions"]
    picked = _spread(qs, 3)
    assert [q["kind"] for q in picked[:2]] == ["commits-between", "changed-count"]
    assert len({q["paper"] for q in picked}) == 3
    top = max((q for q in qs if q["kind"] == "commits-between"), key=lambda q: q["answer"])
    assert picked[0]["id"] == top["id"]
