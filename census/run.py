"""Run Provenome over every paper in census/papers.json, one at a time, and link them.

  GITHUB_TOKEN=... .venv/bin/python census/run.py          resumes: papers already read are skipped

Stores go to census/store/ (git-ignored: about 100 papers is too much to commit), one line per paper to
census/runs.jsonl (time, counts or the error), and the library store linking them to census/store/library.rl.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from provenome.library import build  # noqa: E402
from provenome.pipeline import ingest  # noqa: E402

HERE = Path(__file__).resolve().parent
STORE = HERE / "store"
LOG = HERE / "runs.jsonl"


def main() -> int:
    papers = [p for p in json.loads((HERE / "papers.json").read_text())["papers"] if p.get("arxiv")]
    seen = {}
    for p in papers:  # a paper in both groups is read once
        seen.setdefault(p["arxiv"], p)
    done = set()
    if LOG.exists():
        done = {json.loads(line)["arxiv"] for line in LOG.read_text().splitlines() if line.strip()}
    todo = [p for a, p in seen.items() if a not in done]
    print(f"{len(seen)} papers, {len(done)} already read, {len(todo)} to go", flush=True)
    for i, p in enumerate(todo, 1):
        t0 = time.time()
        row = {"arxiv": p["arxiv"], "group": p["group"], "title": p["title"]}
        try:
            out = ingest(p["arxiv"], progress=lambda *a: None, store_dir=STORE)
            row.update(status="done", counts=out["counts"])
        except Exception as e:  # keep going: the census reports what failed and why
            row.update(status="failed", error=f"{type(e).__name__}: {e}", where=traceback.format_exc().splitlines()[-3:])
        row["seconds"] = round(time.time() - t0, 1)
        with LOG.open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"{i:3}/{len(todo)} {row['status']:6} {row['seconds']:6.1f}s {p['arxiv']:12} {p['title'][:60]}"
              + (f"  [{row['error'][:120]}]" if row["status"] == "failed" else ""), flush=True)
    lib = build(STORE)
    print(f"\nlibrary: {lib['papers']} papers, {lib['results']} results in two or more, verdicts {lib['verdicts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
