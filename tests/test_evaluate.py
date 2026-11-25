"""The evaluation's answer key and grader, without calling any model."""

from __future__ import annotations

import json
from pathlib import Path

from provenome.evaluate import EVALS, grade


def test_question_set_is_well_formed():
    qs = json.loads((EVALS / "questions.json").read_text())["questions"]
    assert len(qs) >= 30 and len({q["id"] for q in qs}) == len(qs)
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
