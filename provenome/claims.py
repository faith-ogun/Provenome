"""Claims in the abstract that a table can test: "best on 12 of 18 datasets", "on all 8 datasets".

Each version's abstract is read separately, so a claim that changed between versions
("all 8" in v1, "7 of 8" in v2) becomes two Claim nodes, one per version.
"""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from .models import MatchedTable

WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUM = r"(\d+|" + "|".join(WORDS) + r")"
THINGS = r"(datasets?|tasks?|benchmarks?|settings?|languages?|domains?|metrics?|splits?|environments?|games?)"
COUNT = re.compile(rf"\b{NUM}\s+(?:out\s+)?of\s+(?:the\s+)?{NUM}\s+(?:[\w\-]+\s+){{0,4}}?{THINGS}", re.I)
ALL = re.compile(rf"\ball\s+(?:of\s+the\s+)?{NUM}\s+(?:[\w\-]+\s+){{0,4}}?{THINGS}", re.I)
POINTS = re.compile(r"by\s+(?:as\s+much\s+as\s+|up\s+to\s+|an?\s+average\s+of\s+|on\s+average\s+)?\+?\s?(\d+(?:\.\d+)?)\s*(?:%|\s*(?:accuracy\s+|absolute\s+)?(?:points?|pts|pp))", re.I)


def _n(s: str) -> int:
    s = s.lower()
    return WORDS[s] if s in WORDS else int(s)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", text) if s.strip()]


def extract(version: str, abstract: str, tables: list[MatchedTable]) -> list[dict]:
    """Claims in one version's abstract, each tied to the table it most likely cites."""
    out = []
    for i, s in enumerate(sentences(abstract)):
        found = []
        for m in COUNT.finditer(s):
            found.append(("count", _n(m.group(1)), _n(m.group(2)), m.group(0)))
        for m in ALL.finditer(s):
            n = _n(m.group(1))
            found.append(("all", n, n, m.group(0)))
        for kind, n, mm, phrase in found:
            points = POINTS.search(s)
            out.append({
                "id": f"{version}:c{i}:{kind}{n}of{mm}", "version": version, "kind": kind, "n": n, "m": mm,
                "phrase": phrase, "text": s, "points": float(points.group(1)) if points else None,
                "table": cited_table(s, mm, version, tables),
            })
    return out


def cited_table(sentence: str, m: int, version: str, tables: list[MatchedTable]) -> str | None:
    """The table whose caption best fits the sentence, preferring one with exactly m rows."""
    best, score = None, 0.0
    for t in tables:
        pt = t.versions.get(version)
        if pt is None:
            continue
        sim = fuzz.token_set_ratio(pt.caption.lower(), sentence.lower()) / 100
        key_words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{4,}", pt.caption) if w[0].isupper()]
        hit = any(w.lower() in sentence.lower() for w in key_words)
        rows = len(pt.rows)
        s = sim + (0.6 if rows == m else 0.2 if abs(rows - m) <= 1 else 0) + (0.3 if hit else 0)
        if pt.number and pt.number[:1].isalpha():
            s -= 0.25   # appendix tables are rarely what an abstract cites
        if s > score:
            best, score = t.key, s
    return best if score >= 0.75 else None
