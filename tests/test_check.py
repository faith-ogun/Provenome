"""provenome check: a paper's authors check their LaTeX draft before posting it (HyenaDNA's own sources as drafts).
Needs the network the first time (arXiv sources are cached in .cache/ afterwards)."""

import shutil

from provenome.check import check
from provenome.pipeline import CACHE
from provenome.sources import arxiv

ID = "2306.15794"


def _source(version: str):
    kind, root = arxiv.fetch_source(ID, version, CACHE)
    assert kind == "tex"
    return root


def test_unchanged_draft():
    r = check(_source("v2"), ID)
    assert r["last"] == "v2" and r["changed"] == [] and r["fails"] == 0 and r["numbers"] > 300


def test_one_cell_edited(tmp_path):
    draft = tmp_path / "paper"
    shutil.copytree(_source("v2"), draft)
    table = draft / "tables" / "source" / "genomic_benchmarks.tex"
    table.write_text(table.read_text().replace("88.8 & 91.3 \\\\", "88.8 & 91.5 \\\\"))
    r = check(draft, ID)
    assert [(c["row"], c["was"], c["now"]) for c in r["changed"]] == [("Coding vs Intergenomic", "91.3", "91.5")]


def test_v1_fails_its_own_margin():
    # v1 printed 87.6 (+3.5) beside a baseline of 88.8: a draft like it fails, and the command exits 1.
    r = check(_source("v1"))
    assert r["fails"] >= 1 and any(c["kind"] == "margin" for c in r["checks"])
