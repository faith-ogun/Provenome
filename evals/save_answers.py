"""Ask three of the Ask page's suggested questions about every committed paper and keep the answers.

  .venv/bin/python evals/save_answers.py        writes store/answers/<arxiv>.json (committed)

The Ask page shows these under "Answered before", so a reader with no model key, or the online copy after its
daily limit, still sees real answers, each with the Cypher it ran. Uses the model Ask is set up with (Gemini on
Google Cloud here); about 24 questions, roughly a dollar.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from provenome.ask import ask  # noqa: E402
from provenome.spend import Meter, OverBudget  # noqa: E402
from provenome.ledger import keys, reads  # noqa: E402

QUESTIONS = [
    "Which numbers changed between the first and last version, and by how much?",
    "Is there a draft value hidden in the LaTeX source that differs from the printed one?",
    "What changed in the code between the versions, and which of those changes could touch the scoring?",
]
# Asked only of papers whose results other papers in the library report (python evals/save_answers.py --cross).
CROSS = "What do other papers in the library report for this paper's results, and do their values match this paper's own?"


def committed() -> list[str]:
    files = subprocess.run(["git", "ls-files", "store/*.rl"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    return [Path(f).stem for f in files]


def shared(arxiv: str) -> bool:
    import relate
    conn = relate.connect(str(ROOT / "store" / "library.rl"), read_only=True)
    try:
        return next(iter(conn.execute("MATCH (r:Report {paper: $a})-[:OF]->(:Result)<-[:OF]-(o:Report) WHERE o.paper <> $a "
                                      "RETURN count(o) AS n", {"a": arxiv})))["n"] > 0
    finally:
        conn.close()


def main() -> int:
    out_dir = ROOT / "store" / "answers"
    out_dir.mkdir(parents=True, exist_ok=True)
    locks: dict[str, threading.Lock] = {}
    read_lock = threading.Lock()
    cross = "--cross" in sys.argv
    jobs = [(a, CROSS) for a in committed() if shared(a)] if cross else [(a, q) for a in committed() for q in QUESTIONS]
    if "--all" not in sys.argv:  # resumed: ask only what has no saved answer yet
        have = {(a, r["question"]) for a in committed() if (out_dir / f"{a}.json").exists()
                for r in json.loads((out_dir / f"{a}.json").read_text())}
        jobs = [j for j in jobs if j not in have]
    results: dict[str, list] = {a: [] for a in committed()}
    cap = float(sys.argv[sys.argv.index("--max-eur") + 1]) if "--max-eur" in sys.argv else 1.0
    meter = Meter(cap=cap, label="Saving answers")  # every model call counted; none starts past the cap
    print(f"{len(jobs)} questions to ask; cost cap EUR {cap:.2f} (--max-eur to change it)", flush=True)

    def one(job):
        arxiv, q = job
        lock = locks.setdefault(arxiv, threading.Lock())
        t0 = time.time()
        try:
            r = ask(ROOT / "store" / f"{arxiv}.rl", lock, q, meter=meter)
        except OverBudget as e:
            print(f"{arxiv} not asked: {e}", flush=True)
            return
        print(f"{arxiv} {round(time.time() - t0)}s {'ok' if r.get('answer') else 'FAILED ' + str(r.get('error'))[:120]} | {q[:50]}", flush=True)
        if r.get("answer"):
            with read_lock:  # Relate allows one connection per store per process
                read = keys(reads(ROOT / "store", arxiv, list(zip(r.get("queries", []), r.get("outputs", [])))))
            results[arxiv].append({"question": q, "answer": r["answer"], "queries": r.get("queries", []),
                                   "model": r.get("model"), "asked": time.strftime("%Y-%m-%d", time.gmtime()),
                                   "seconds": round(time.time() - t0, 1), "reads": read})

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one, jobs))
    order = QUESTIONS + [CROSS]
    for arxiv, rows in results.items():
        f = out_dir / f"{arxiv}.json"
        kept = [r for r in (json.loads(f.read_text()) if f.exists() else []) if r["question"] not in {x["question"] for x in rows}]
        rows = sorted(kept + rows, key=lambda r: order.index(r["question"]) if r["question"] in order else 99)
        if rows:
            f.write_text(json.dumps(rows, indent=1))
    print(f"saved {sum(len(v) for v in results.values())} of {len(jobs)} answers; measured cost EUR {meter.eur:.2f} "
          f"over {meter.calls} model calls")
    return 0


if __name__ == "__main__":
    sys.exit(main())
