"""Summarise the rebuild runs: final-epoch and best-epoch test accuracy per seed."""
import json
import statistics as st
import sys
from pathlib import Path

RUNS = Path(__file__).resolve().parent / "runs"
for prefix in sys.argv[1:] or ["coding", "cohn"]:
    rows = []
    for f in sorted(RUNS.glob(f"{prefix}_seed*.jsonl")):
        lines = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        meta, eps = lines[0]["meta"], [l for l in lines[1:] if "epoch" in l]
        if not eps:
            continue
        best = max(eps, key=lambda r: r["test_acc"])
        rows.append((meta["seed"], len(eps), eps[-1]["test_acc"] * 100, best["test_acc"] * 100, best["epoch"],
                     eps[-1]["elapsed_s"], [round(e["test_acc"] * 100, 2) for e in eps]))
    if not rows:
        continue
    print(f"== {prefix}")
    for seed, n, fin, b, be, secs, curve in rows:
        print(f"seed {seed}: epochs {n}, final {fin:.2f}, best {b:.2f} (epoch {be}), {secs/60:.1f} min | {curve}")
    fins, bests = [r[2] for r in rows], [r[3] for r in rows]
    sd = (lambda v: st.stdev(v) if len(v) > 1 else 0.0)
    print(f"mean final {st.mean(fins):.2f} ± {sd(fins):.2f} | mean best {st.mean(bests):.2f} ± {sd(bests):.2f} | n={len(rows)}")
