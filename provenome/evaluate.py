"""The evaluation: does the Relate store let a model answer questions it cannot answer alone?

  python -m provenome.evaluate build        write evals/questions.json from the stores (no model, no network)
  python -m provenome.evaluate run          ask Claude every question twice, alone and with the store; grade; report
  python -m provenome.evaluate run --limit 5 --papers 2306.15794

Every question's answer is computed by a Cypher query on the paper's store, and the query is kept
with the question, so anyone can check the answer key. Grading is done by code (numbers within
a tolerance, dates, short hashes), never by another model.
"""

from __future__ import annotations

import argparse
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import relate

from .pipeline import STORE

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
FINAL = "\n\nEnd your reply with one line that starts with FINAL: and gives only the answer (numbers, a date as YYYY-MM-DD, or a short commit hash). If you do not know, write FINAL: unknown."


def _rows(conn, q: str, **p) -> list[dict]:
    return [dict(r) for r in conn.execute(q, p)]


def _short(title: str, method: str | None) -> str:
    """The same short name the site shows: a distinctive method name, else the title before its colon."""
    head = title.split(":")[0] if ":" in title else " ".join(title.split()[:4])
    return method if method and (re.search(r"[A-Z].*[A-Z]", method) or method == head) else head


def build() -> list[dict]:
    """Questions from every store in the library, with answers and the Cypher that produced them."""
    out: list[dict] = []
    for path in sorted(STORE.glob("*.rl")):
        conn = relate.connect(str(path), read_only=True)
        try:
            p = _rows(conn, "MATCH (p:Paper) RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method")[0]
            name = f"{_short(p['title'], p['method'])} (arXiv {p['arxiv']})"
            vs = _rows(conn, "MATCH (v:Version) RETURN v.name AS name, v.date AS date ORDER BY v.n")
            first, last = vs[0], vs[-1]

            def add(kind: str, question: str, answer, atype: str, cypher: str, **params):
                out.append({"id": f"{p['arxiv']}:{kind}", "paper": p["arxiv"], "kind": kind, "question": question,
                            "answer": answer, "type": atype, "cypher": " ".join(cypher.split()), "params": params})

            if len(vs) > 1:
                q = """MATCH (n:Number)-[a:VALUE_IN]->(:Version {name: $a}), (n)-[b:VALUE_IN]->(:Version {name: $b})
                       WHERE abs(a.value - b.value) > 0.0001 RETURN count(n) AS n"""
                n = _rows(conn, q, a=first["name"], b=last["name"])[0]["n"]
                add("changed-count", f"In {name}, how many numbers printed in the paper's tables have a different value in "
                    f"{last['name']} than in {first['name']}?", n, "number", q, a=first["name"], b=last["name"])

                q = """MATCH (n:Number)-[:OF]->(t:Table)-[i:IN]->(:Version {name: $b}),
                             (n)-[a:VALUE_IN]->(:Version {name: $a}), (n)-[b2:VALUE_IN]->(:Version {name: $b})
                       WHERE abs(a.value - b2.value) > 0.0001 AND i.number IS NOT NULL
                       RETURN i.number AS t, n.row AS row, n.column AS col, a.value AS va, b2.value AS vb, n.ours AS ours,
                              abs(b2.value - a.value) AS delta
                       ORDER BY ours DESC, delta DESC, t LIMIT 1"""
                r = _rows(conn, q, a=first["name"], b=last["name"])
                if r:
                    r = r[0]
                    add("changed-cell", f"In {name}, what value did Table {r['t']} report for the row “{r['row']}”, column "
                        f"“{r['col']}”, in {first['name']}, and what value in {last['name']}?", [r["va"], r["vb"]], "numbers", q,
                        a=first["name"], b=last["name"])

            # Prefer a draft value that matches no printed version at all: the telling kind.
            q = """MATCH (n:Number)-[d:DRAFT_IN]->(v:Version), (n)-[p:VALUE_IN]->(v), (n)-[:OF]->(t:Table)-[i:IN]->(v)
                   WHERE abs(d.value - p.value) > 0.05 AND i.number IS NOT NULL
                   WITH n, d, p, v, i, NOT EXISTS { MATCH (n)-[x:VALUE_IN]->() WHERE abs(x.value - d.value) < 0.05 } AS novel
                   RETURN v.name AS ver, v.n AS vn, i.number AS t, n.row AS row, n.column AS col, d.value AS dv, p.value AS pv, novel
                   ORDER BY novel DESC, vn, t LIMIT 1"""
            r = _rows(conn, q)
            if r:
                r = r[0]
                add("hidden-draft", f"The {r['ver']} LaTeX source of {name} keeps a commented-out copy of Table {r['t']}. What "
                    f"value does that hidden draft give for the row “{r['row']}”, column “{r['col']}”, where the printed "
                    f"table says {r['pv']:g}?", r["dv"], "number", q)

            repo = _rows(conn, "MATCH (r:Repo) RETURN r.url AS url")
            if repo and len(vs) > 1:
                q = "MATCH (a:Version {name: $a}), (b:Version {name: $b}), (c:Commit) WHERE a.date < c.date < b.date RETURN count(c) AS n"
                add("commits-between", f"How many commits were made to the code repository of {name} ({repo[0]['url']}) "
                    f"between the posting of arXiv {first['name']} and {last['name']}?",
                    _rows(conn, q, a=first["name"], b=last["name"])[0]["n"], "number", q, a=first["name"], b=last["name"])
                q = "MATCH (a:Version {name: $a}), (c:Commit) WHERE c.date > a.date RETURN c.short AS sha ORDER BY c.date LIMIT 1"
                r = _rows(conn, q, a=first["name"])
                if r:
                    add("first-commit-after", f"What is the short hash of the first commit to {repo[0]['url']} after arXiv "
                        f"{first['name']} of {name} was posted?", r[0]["sha"], "hash", q, a=first["name"])

            # The paper's own checkpoint: a model published under the repository's owner or named after the method.
            owner = repo[0]["url"].split("github.com/")[1].split("/")[0].lower() if repo else ""
            method = (p["method"] or "").lower().replace("-", "")
            q = "MATCH (k:Checkpoint {kind: 'model'}) RETURN k.id AS id, k.created AS created ORDER BY k.created"
            r = [x for x in _rows(conn, q) if owner and x["id"].split("/")[0].lower() == owner
                 or method and method in x["id"].lower().replace("-", "")][:1]
            if r:
                add("checkpoint-date", f"On what date was the Hugging Face checkpoint {r[0]['id']}, linked from the code of "
                    f"{name}, first published?", r[0]["created"][:10], "date", q)

            q = """MATCH (c:Check {kind: 'claim', severity: 'fail'})-[:FLAGS]->(cl:Claim)-[:CITES]->(t:Table)-[i:IN]->(v:Version)
                   WHERE v.name = cl.version RETURN cl.version AS v, cl.phrase AS phrase, i.number AS t, c.detail AS detail LIMIT 1"""
            r = _rows(conn, q)
            if r:
                r = r[0]
                m = re.search(r"best on (\d+) of (\d+) rows", r["detail"])
                if m:
                    add("claim-check", f"The {r['v']} abstract of {name} claims “{r['phrase']}”. In that version's Table {r['t']}, "
                        f"on how many rows is the paper's own method actually the best?", int(m.group(1)), "number", q)

            q = """MATCH (r:Rebuild)-[:REBUILDS]->(n:Number) RETURN n.row AS row, n.column AS col, r.final AS final LIMIT 1"""
            r = _rows(conn, q)
            if r:
                r = r[0]
                add("rebuild", f"{name} was rebuilt on a laptop from public parts. What test accuracy did the rebuild reach for "
                    f"“{r['row']}” ({r['col']}) after the last epoch, as a mean over seeds?", r["final"], "number", q)
        finally:
            conn.close()
    return out


# ------------------------------------------------------------------ grading

def _final(text: str) -> str:
    m = list(re.finditer(r"FINAL:\s*(.+)", text or ""))
    return m[-1].group(1).strip() if m else ""


def _numbers(s: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", s)]


def grade(item: dict, text: str) -> bool:
    f = _final(text)
    if not f or f.lower().startswith("unknown"):
        return False
    t = item["type"]
    if t == "number":
        nums = _numbers(f)
        return bool(nums) and abs(nums[0] - float(item["answer"])) <= max(0.051, abs(float(item["answer"])) * 1e-6)
    if t == "numbers":
        nums = _numbers(f)
        return len(nums) >= len(item["answer"]) and all(abs(a - b) <= 0.051 for a, b in zip(nums, item["answer"]))
    if t == "date":
        return item["answer"] in f
    if t == "hash":
        return f.lower().strip("` ")[:7] == str(item["answer"]).lower()[:7]
    return str(item["answer"]).lower() in f.lower()


# ------------------------------------------------------------------ running

def run(limit: int | None, papers: list[str] | None) -> dict:
    from .ask import answer, route_name

    qs = json.loads((EVALS / "questions.json").read_text())["questions"]
    if papers:
        qs = [q for q in qs if q["paper"] in papers]
    if limit:
        qs = qs[:limit]
    route = route_name()
    results = []
    for i, q in enumerate(qs, 1):
        row = {"id": q["id"], "question": q["question"], "expected": q["answer"]}
        for cond, path in (("alone", None), ("with_store", STORE / f"{q['paper']}.rl")):
            t0 = time.time()
            r = answer(q["question"] + FINAL, path, threading.Lock() if path else None, system_extra=FINAL)
            if r.get("error"):
                raise SystemExit(f"Stopped: {r['error']}")
            row[cond] = {"correct": grade(q, r["answer"]), "final": _final(r["answer"]), "queries": len(r["queries"]),
                         "seconds": round(time.time() - t0, 1), "usage": r.get("usage")}
        results.append(row)
        print(f"{i}/{len(qs)} {q['id']}: alone {'right' if row['alone']['correct'] else 'wrong'}, "
              f"with the store {'right' if row['with_store']['correct'] else 'wrong'}")
    score = {c: sum(r[c]["correct"] for r in results) for c in ("alone", "with_store")}
    report = {"when": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "route": route, "n": len(results),
              "score": score, "results": results}
    out = EVALS / "results"
    out.mkdir(parents=True, exist_ok=True)
    stamp = report["when"].replace(":", "").replace("-", "")
    (out / f"{stamp}.json").write_text(json.dumps(report, indent=2))
    (EVALS / "RESULTS.md").write_text(_markdown(report))
    return report


def _markdown(r: dict) -> str:
    lines = [f"# Evaluation results", "",
             f"Run {r['when']} through {r['route']}, {r['n']} questions.", "",
             f"| | Correct |", "|---|---|",
             f"| Claude alone | {r['score']['alone']} of {r['n']} |",
             f"| Claude with the Provenome store | {r['score']['with_store']} of {r['n']} |", "",
             "| Question | Expected | Alone | With the store |", "|---|---|---|---|"]
    for x in r["results"]:
        exp = ", ".join(map(str, x["expected"])) if isinstance(x["expected"], list) else str(x["expected"])
        mark = lambda c: ("right" if x[c]["correct"] else "wrong") + f" ({x[c]['final'] or 'no answer'})"
        lines.append(f"| {x['id']} | {exp} | {mark('alone')} | {mark('with_store')} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m provenome.evaluate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int)
    r.add_argument("--papers", nargs="*")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        qs = build()
        EVALS.mkdir(exist_ok=True)
        (EVALS / "questions.json").write_text(json.dumps(
            {"about": "Questions about the papers in store/. Each answer comes from the Cypher query kept with it; "
                      "rebuild with: python -m provenome.evaluate build", "questions": qs}, indent=2))
        kinds = {}
        for q in qs:
            kinds[q["kind"]] = kinds.get(q["kind"], 0) + 1
        print(f"{len(qs)} questions from {len({q['paper'] for q in qs})} papers: {kinds}")
        return 0
    rep = run(a.limit, a.papers)
    print(f"\nClaude alone: {rep['score']['alone']} of {rep['n']}. With the store: {rep['score']['with_store']} of {rep['n']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
