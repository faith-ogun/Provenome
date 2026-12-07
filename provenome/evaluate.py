"""The evaluation: does the Relate store let a model answer questions it cannot answer alone?

  python -m provenome.evaluate build        write evals/questions.json from the stores (no model, no network)
  python -m provenome.evaluate run          ask the model every question three ways (alone, plain search, the store); grade; report
  python -m provenome.evaluate run --limit 5 --papers 2306.15794
  python -m provenome.evaluate report       rewrite evals/RESULTS.md from the saved runs (no model)

PROVENOME_GEMINI_MODEL picks the model; RESULTS.md shows the latest full run of each model side by side.

Every question's answer is computed by a Cypher query on the paper's store, and the query is kept
with the question, so anyone can check the answer key. Grading is done by code (numbers within
a tolerance, dates, short hashes), never by another model.
"""

from __future__ import annotations

import argparse
import os
import json
import re
import statistics
import subprocess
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


def _local_only(path: Path) -> bool:
    """True for a store git ignores, so the question set covers only stores anyone who clones the repo has."""
    try:
        return subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=STORE.parent, capture_output=True).returncode == 0
    except OSError:
        return False


def build() -> list[dict]:
    """Questions from every store in the library, with answers and the Cypher that produced them."""
    out: list[dict] = []
    from .library import paper_stores
    for path in paper_stores(STORE):
        if _local_only(path):
            continue  # a store kept out of git (RealMLP): judges would not have it, so it has no questions
        conn = relate.connect(str(path), read_only=True)
        try:
            p = _rows(conn, "MATCH (p:Paper) RETURN p.arxiv AS arxiv, p.title AS title, p.method AS method")[0]
            name = f"{_short(p['title'], p['method'])} (arXiv {p['arxiv']})"
            vs = _rows(conn, "MATCH (v:Version) RETURN v.name AS name, v.date AS date, v.tables AS tables ORDER BY v.n")
            first, last = vs[0], vs[-1]
            # Compare tables from the first version whose tables were read: a version posted as a PDF only
            # (Mamba's v1) or with no tables (Reflexion's v1) would make "0 changed" an empty comparison.
            read = [v for v in vs if v.get("tables")]
            t_first = read[0] if read else first

            def add(kind: str, question: str, answer, atype: str, cypher: str, **params):
                out.append({"id": f"{p['arxiv']}:{kind}", "paper": p["arxiv"], "kind": kind, "question": question,
                            "answer": answer, "type": atype, "cypher": " ".join(cypher.split()), "params": params})

            both = """MATCH (n:Number)-[:VALUE_IN]->(:Version {name: $a}), (n)-[:VALUE_IN]->(:Version {name: $b})
                      RETURN count(n) AS n"""
            if t_first is not last and _rows(conn, both, a=t_first["name"], b=last["name"])[0]["n"]:
                first_t = t_first
                q = """MATCH (n:Number)-[a:VALUE_IN]->(:Version {name: $a}), (n)-[b:VALUE_IN]->(:Version {name: $b})
                       WHERE abs(a.value - b.value) > 0.0001 RETURN count(n) AS n"""
                n = _rows(conn, q, a=first_t["name"], b=last["name"])[0]["n"]
                add("changed-count", f"In {name}, how many numbers printed in the paper's tables have a different value in "
                    f"{last['name']} than in {first_t['name']}?", n, "number", q, a=first_t["name"], b=last["name"])

                q = """MATCH (n:Number)-[:OF]->(t:Table)-[i:IN]->(:Version {name: $b}),
                             (n)-[a:VALUE_IN]->(:Version {name: $a}), (n)-[b2:VALUE_IN]->(:Version {name: $b})
                       WHERE abs(a.value - b2.value) > 0.0001 AND i.number IS NOT NULL
                       RETURN i.number AS t, n.row AS row, n.column AS col, a.value AS va, b2.value AS vb, n.ours AS ours,
                              abs(b2.value - a.value) AS delta
                       ORDER BY ours DESC, delta DESC, t LIMIT 1"""
                r = _rows(conn, q, a=first_t["name"], b=last["name"])
                if r:
                    r = r[0]
                    add("changed-cell", f"In {name}, what value did Table {r['t']} report for the row “{r['row']}”, column "
                        f"“{r['col']}”, in {first_t['name']}, and what value in {last['name']}?", [r["va"], r["vb"]], "numbers", q,
                        a=first_t["name"], b=last["name"])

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
    return out + _cross()


def _cross() -> list[dict]:
    """Questions only the library store answers: the same result reported by two papers. The answers come from a
    library built over the committed stores alone, so anyone who clones the repository gets the same ones."""
    import tempfile

    from .library import build as build_library, paper_stores
    committed = [p for p in paper_stores(STORE) if not _local_only(p)]
    out: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        lib = Path(tmp) / "library.rl"
        build_library(stores=committed, out=lib)
        conn = relate.connect(str(lib), read_only=True)
        try:
            def add(kind: str, paper: str, question: str, answer, atype: str, cypher: str, **params):
                out.append({"id": f"library:{kind}", "paper": paper, "store": "library", "kind": kind, "question": question,
                            "answer": answer, "type": atype, "cypher": " ".join(cypher.split()), "params": params})

            edges = _rows(conn, """
                MATCH (o:Report)-[s:SAME_RESULT]->(h:Report)-[:IN]->(home:Paper), (o)-[:IN]->(p:Paper)
                RETURN p.arxiv AS other, p.title AS other_title, p.method AS other_method, o.table AS table, o.row AS orow,
                       o.slug AS slug, o.last AS value, o.scaled AS oscaled, home.arxiv AS home, home.title AS home_title,
                       home.method AS home_method, h.row AS row, h.scaled AS hscaled
                ORDER BY o.table, h.row""")
            if not edges:
                return out
            by_table: dict[str, dict] = {}
            for e in edges:
                by_table.setdefault(e["table"], e)
            q = """MATCH (o:Report {paper: $other, slug: $slug}) RETURN o.last AS value"""
            for i, e in enumerate(list(by_table.values())[:2], 1):
                other = f"{_short(e['other_title'], e['other_method'])} (arXiv {e['other']})"
                add(f"cross-value-{i}", e["home"],
                    f"In the Provenome library, {other} reports its own value for {e['home_method']} on “{e['row']}” in its "
                    f"Table {e['table']}. What value does it print there, exactly as printed?", e["value"], "number", q,
                    other=e["other"], slug=e["slug"])
            e = edges[0]
            a, b = e["home"], e["other"]
            pair = (f"{_short(e['home_title'], e['home_method'])} (arXiv {a}) and "
                    f"{_short(e['other_title'], e['other_method'])} (arXiv {b})")
            q = """MATCH (:Paper {arxiv: $a})<-[:IN]-(:Report)-[:OF]->(x:Result)<-[:OF]-(:Report)-[:IN]->(:Paper {arxiv: $b})
                   RETURN count(DISTINCT x) AS n"""
            add("cross-pair-count", a, f"According to the Provenome library, how many results (the same dataset and the same "
                f"method) do {pair} both report?", _rows(conn, q, a=a, b=b)[0]["n"], "number", q, a=a, b=b)
            q = """MATCH (o:Report)-[:SAME_RESULT]->(:Report {paper: $a}) RETURN count(o) AS n"""
            add("cross-reported", a, f"In the Provenome library, how many values do other papers report for results of "
                f"{e['home_method']}, the method {_short(e['home_title'], e['home_method'])} (arXiv {a}) introduced?",
                _rows(conn, q, a=a)[0]["n"], "number", q, a=a)
            gap = next((x for x in edges if "regulatory" in x["row"].lower()), edges[0])
            q = """MATCH (o:Report {paper: $other, slug: $slug})-[:SAME_RESULT]->(h:Report)
                   RETURN round(abs(h.scaled[size(h.scaled) - 1] - o.scaled[size(o.scaled) - 1]) * 10) / 10 AS gap"""
            add("cross-gap", gap["home"], f"By how many percentage points does the value {gap['other_method']} (arXiv "
                f"{gap['other']}) reports for {gap['home_method']} on “{gap['row']}” differ from {gap['home_method']}'s own "
                f"value in its latest version, according to the Provenome library?",
                round(abs(gap["hscaled"][-1] - gap["oscaled"][-1]), 1), "number", q, other=gap["other"], slug=gap["slug"])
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

COSTLY_KINDS = ("commits-between", "changed-count")  # plain search pages through every commit or number for these


def _spread(qs: list[dict], n: int) -> list[dict]:
    """n questions for a cost estimate, the costly ones first: the costly kinds before the rest, within a kind the one
    with the largest count (more commits or changed numbers to page through), each from a different paper where it can
    be. On 7 Dec 2026 the first three questions, all from one small repository, put a full run at EUR 2.93; the run
    reached its EUR 3.50 cap with 11 questions left, so the estimate now leans high."""
    kinds: dict[str, list[dict]] = {}
    for q in qs:
        kinds.setdefault(q["kind"], []).append(q)
    size = lambda q: q["answer"] if isinstance(q["answer"], (int, float)) else 0
    order = [k for k in COSTLY_KINDS if k in kinds] + [k for k in kinds if k not in COSTLY_KINDS]
    out: list[dict] = []
    papers: set[str] = set()
    while len(out) < min(n, len(qs)):
        for k in order:
            left = sorted((q for q in kinds[k] if q not in out), key=size, reverse=True)
            if left and len(out) < n:
                pick = next((q for q in left if q["paper"] not in papers), left[0])
                out.append(pick)
                papers.add(pick["paper"])
    return out


COST_KEYS = ("calls", "input", "cached", "output", "eur", "unpriced_calls")


def _add_cost(a: dict, b: dict) -> dict:
    out = {k: (a.get(k) or 0) + (b.get(k) or 0) for k in COST_KEYS}
    out["eur"] = round(out["eur"], 4)
    return out


def _answers_cost(rows) -> dict:
    """What saved answers cost, from each answer's own usage record (for partial files written before 7 Dec 2026)."""
    total: dict = {}
    for r in rows:
        for c in ("alone", "search", "with_store"):
            u = (r.get(c) or {}).get("usage") or {}
            total = _add_cost(total, {k: u.get(k, 0) for k in ("calls", "input", "cached", "output", "eur")})
    return total


def run(limit: int | None, papers: list[str] | None, workers: int = 3, max_eur: float = 2.0, estimate: int | None = None,
        budget: int | None = None) -> dict:
    """Ask every question three ways, three at a time. Progress is saved after each question, so a run
    that stops (a network error, a closed laptop, the cost cap) resumes where it left off.

    Every model call is counted and priced (spend.py); no new call starts once the run has spent max_eur. With
    estimate=N it answers only the first N questions (kept for the full run, so nothing is paid twice), prints what
    they cost, and projects the cost of the whole set.

    With budget=N, the two tool arms (plain search and the store) each get the same N queries per answer, then must
    answer from what those returned; the model alone is not asked again. Results go to their own files
    (evals/results/budget<N>-*.json and evals/EQUAL_BUDGET.md), so the main results stay as they are."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from .ask import answer, answer_by_search, load_env, route_name
    from .spend import Meter, OverBudget, google_meter, month_start

    qs = json.loads((EVALS / "questions.json").read_text())["questions"]
    if papers:
        qs = [q for q in qs if q["paper"] in papers]
    everything = len(qs)
    if limit:
        qs = qs[:limit]
    if estimate:
        qs = _spread(qs, estimate)
    route = route_name()
    meter = Meter(cap=max_eur, label="This evaluation run")
    load_env()
    project = os.environ.get("PROVENOME_GCP_PROJECT")
    if project:
        try:  # what Google's meter already shows this month, before anything is spent
            g = google_meter(project, month_start())
            print(f"Google's meter for {project} this month: up to EUR {g['eur_upper']:.2f} so far.", flush=True)
        except Exception as e:
            print(f"Google's meter could not be read ({type(e).__name__}); the run's own meter still applies.", flush=True)
    print(f"Cost cap for this run: EUR {max_eur:.2f}. Every model call is counted; no new one starts past the cap.", flush=True)
    out = EVALS / "results"
    out.mkdir(parents=True, exist_ok=True)
    partial = out / (f"partial-budget{budget}.json" if budget else "partial.json")
    conds_run = ("with_store", "search") if budget else ("alone", "with_store", "search")
    done: dict[str, dict] = {}
    earlier: dict = {}  # what the answers resumed from a partial file cost, so the report and cap cover the whole run
    if partial.exists():
        saved = json.loads(partial.read_text())
        if saved.get("route") == route:
            done = {r["id"]: r for r in saved["results"]}
            earlier = saved.get("cost") or _answers_cost(saved["results"])
    if earlier.get("eur"):
        print(f"Resumed answers already cost EUR {earlier['eur']:.2f}; this run's cap counts them.", flush=True)
        meter.cap = max(0.0, max_eur - earlier["eur"])
    lost = lambda r: any(r.get(c, {}).get("error") or c not in r for c in conds_run)
    stale = lambda q: done[q["id"]].get("question") != q["question"] or done[q["id"]].get("expected") != q["answer"]
    todo = [q for q in qs if q["id"] not in done or lost(done[q["id"]]) or stale(q)]
    print(f"{len(done)} answered already, {len(todo)} to go, through {route}", flush=True)
    locks = {q["paper"]: threading.Lock() for q in qs}   # one lock per store: Relate allows one connection at a time
    save_lock = threading.Lock()

    def one(q: dict) -> dict:
        row = dict(done.get(q["id"], {}), id=q["id"], question=q["question"], expected=q["answer"])
        for cond, path in (("alone", None), ("with_store", STORE / f"{q['paper']}.rl"), ("search", None)):
            if cond not in conds_run:
                continue
            if cond in row and not row[cond].get("error") and not stale(q):
                continue  # resumed: this condition was answered already
            if meter.over:
                row.pop(cond, None)  # not answered: the next run picks it up
                continue
            t0 = time.time()
            try:
                if cond == "search":
                    from .flat import Search, documents
                    r = answer_by_search(q["question"] + FINAL, Search(documents(STORE / f"{q['paper']}.rl", STORE / "library.rl")),
                                         system_extra=FINAL, meter=meter, max_tools=budget)
                else:
                    r = answer(q["question"] + FINAL, path, locks[q["paper"]] if path else None, system_extra=FINAL,
                               meter=meter, max_tools=budget)
            except OverBudget:
                row.pop(cond, None)
                continue
            if r.get("error"):
                row[cond] = {"correct": False, "final": "", "error": r["error"], "queries": len(r.get("queries", [])),
                             "seconds": round(time.time() - t0, 1)}
                continue
            row[cond] = {"correct": grade(q, r["answer"]), "final": _final(r["answer"]), "queries": len(r["queries"]),
                         "seconds": round(time.time() - t0, 1), "usage": r.get("usage")}
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(one, q): q for q in todo}
        for f in as_completed(futures):
            row = f.result()
            with save_lock:
                done[row["id"]] = row
                partial.write_text(json.dumps({"route": route, "results": list(done.values()),
                                               "cost": _add_cost(earlier, meter.summary())}, indent=2))
            mark = lambda c: "-" if c not in conds_run else "not run" if c not in row else "error" if row[c].get("error") else ("right" if row[c]["correct"] else "wrong")
            print(f"{sum(q['id'] in done for q in qs)}/{len(qs)} {row['id']}: alone {mark('alone')}, plain search {mark('search')}, "
                  f"with the store {mark('with_store')}; EUR {meter.eur:.2f} spent", flush=True)

    cost = dict(_add_cost(earlier, meter.summary()), cap_eur=max_eur)
    print(f"\nThis run, resumed answers included: {cost['calls']} model calls, {cost['input']:,} input tokens ({cost['cached']:,} cached), "
          f"{cost['output']:,} output tokens, EUR {cost['eur']:.2f}" + (" (stopped at the cap)" if meter.over else ""), flush=True)
    if cost["unpriced_calls"]:
        print(f"{cost['unpriced_calls']} calls were to a model with no price in spend.PRICES, so the cap could not apply to them.")
    if estimate:
        answered = [done[q["id"]] for q in qs if q["id"] in done]
        per = cost["eur"] / max(1, len(answered))
        print(f"Measured: EUR {per:.3f} per question (three answers each). Projected for all {everything} questions: "
              f"EUR {per * everything:.2f}. Run again with --max-eur above that to finish; these answers are kept.")
        return {"estimate": True, "cost": cost, "per_question_eur": per, "projected_eur": per * everything}

    results = [done[q["id"]] for q in qs if q["id"] in done]
    errors = sum(1 for r in results for c in conds_run if r.get(c, {}).get("error") or c not in r)
    score = {c: sum(r.get(c, {}).get("correct", False) for r in results) for c in conds_run}
    public = re.sub(r" \([^)]*\)$", "", route)  # the saved report leaves out the Google Cloud project id
    results = json.loads(json.dumps(results).replace(json.dumps(route)[1:-1], json.dumps(public)[1:-1]))  # error texts too
    report = {"when": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "route": public, "n": len(results),
              "score": score, "errors": errors, "cost": cost, "budget": budget, "results": results}
    stamp = report["when"].replace(":", "").replace("-", "")
    if budget:
        (out / f"budget{budget}-{stamp}.json").write_text(json.dumps(report, indent=2))
        (EVALS / "EQUAL_BUDGET.md").write_text(_budget_markdown())
    else:
        (out / f"{stamp}.json").write_text(json.dumps(report, indent=2))
        (EVALS / "RESULTS.md").write_text(_markdown(_full_runs()))
    if not errors:
        partial.unlink(missing_ok=True)
    return report


def _budget_markdown() -> str:
    """The equal-budget runs side by side: for each budget, the latest run's score for plain search and the store."""
    runs, spent, retried = {}, {}, {}
    for f in sorted((EVALS / "results").glob("budget*-*.json")):
        r = json.loads(f.read_text())
        b = r["budget"]
        if b in runs:  # a later run of the same budget resumes the earlier one: it reruns only the answers lost to errors
            retried[b] = retried.get(b, 0) + runs[b].get("errors", 0)
        runs[b] = r  # the latest run per budget wins (files sort by time)
        spent[b] = spent.get(b, 0) + r.get("cost", {}).get("eur", 0)  # each run pays only for what it ran
    lines = ["# The same budget of queries for both arms", "",
             "Each tool arm gets the same number of queries per answer, then must answer from what they returned. "
             "Plain search reads the same facts as short text documents behind a keyword search; the store answers with "
             "read-only Cypher on the paper's Relate store and the library store. Same 36 questions, same model, graded "
             "by code (`python -m provenome.evaluate run --budget N`). With no budget both arms answer all 36 "
             "([RESULTS.md](./RESULTS.md)).", "",
             "| Queries per answer | Plain search | The Provenome store | Held out: plain search | Held out: the store | Cost |",
             "|---|---|---|---|---|---|"]
    for b in sorted(runs):
        r = runs[b]
        res = r["results"]
        held = [x for x in res if not x["id"].startswith("2306.15794:")]
        c = lambda rows, k: sum(1 for x in rows if x.get(k, {}).get("correct"))
        lines.append(f"| {b} | {c(res, 'search')} of {len(res)} | {c(res, 'with_store')} of {len(res)} | "
                     f"{c(held, 'search')} of {len(held)} | {c(held, 'with_store')} of {len(held)} | "
                     f"EUR {spent[b]:.2f} |")
    arm = {"search": "plain search", "with_store": "the store"}
    notes = []
    for b in sorted(runs):
        left = {k: sum(1 for x in runs[b]["results"] if x.get(k, {}).get("error")) for k in arm}
        left_text = " and ".join(f"{n} of {arm[k]}'s" for k, n in left.items() if n)
        if retried.get(b):
            notes.append(f"With {b} queries, {retried[b]} answers stopped on an error from the model's provider before "
                         "reaching the grader and were run again; an answer that reached the grader is never rerun.")
        if left_text:
            notes.append(f"{left_text[0].upper() + left_text[1:]} answers still end in a provider error and count as misses "
                         "(the same command retries them).")
    lines += [""] + ([" ".join(notes), ""] if notes else []) + [
              f"Model: {next(iter(runs.values()))['route'] if runs else 'none yet'}. Every model call was counted and "
              "priced (`provenome/spend.py`); the cost covers every run.", ""]
    mark = lambda a: "error" if a.get("error") else f"{'right' if a.get('correct') else 'wrong'} ({a.get('final') or 'no answer'})"
    for b in sorted(runs):
        differ = [x for x in runs[b]["results"] if x.get("search", {}).get("correct") != x.get("with_store", {}).get("correct")]
        if differ:
            lines += [f"## Where the two differ, with {b} queries", "", "| Question | Expected | Plain search | With the store |",
                      "|---|---|---|---|"]
            lines += [f"| {x['id']} | {x['expected']} | {mark(x['search'])} | {mark(x['with_store'])} |" for x in differ]
            lines.append("")
    return "\n".join(lines)


def _tokens(a: dict) -> int:
    """The context when the model answered (runs before 2 Dec 2026 kept only the final call's input and output)."""
    u = a.get("usage") or {}
    return u["context"] if "context" in u else (u.get("input") or 0) + (u.get("output") or 0)


def _effort(res: list[dict], model: str) -> list[str]:
    """What each answer took, on the questions both tool conditions got right: the number of tool calls, and the size
    of the model's context when it answered (the final call's tokens: the question, every tool call and every result it
    read, and the answer). That is how much text it had to read, not what the answer cost: an answer makes several
    calls, each sending the conversation again, and those calls are not counted here. Seconds are left out, because
    they mostly measure the provider's queue."""
    both = [x for x in res if x.get("search", {}).get("correct") and x.get("with_store", {}).get("correct")]
    if not both:
        return []
    dated = [x for x in both if x["id"].split(":")[1] in ("commits-between", "first-commit-after")]
    rows = [f"## What each answer took: {model}", "",
            f"On the {len(both)} questions both plain search and the store answered correctly:", "",
            "| | Median tool calls | Context when it answered, all questions (tokens) | Median tool calls, commits by date |", "|---|---|---|---|"]
    for c, label in (("search", "Plain search"), ("with_store", "The Provenome store")):
        med = statistics.median(x[c]["queries"] for x in both)
        tok = sum(_tokens(x[c]) for x in both)
        dq = statistics.median(x[c]["queries"] for x in dated) if dated else 0
        rows.append(f"| {label} | {med:g} | {tok:,} | {dq:g} |")
    s_tok = sum(_tokens(x["search"]) for x in both)
    g_tok = sum(_tokens(x["with_store"]) for x in both)
    rows += ["", f"Plain search reaches the same answers by reading more: by the time it answers, it has {s_tok / max(1, g_tok):.1f} "
             "times as much text in front of it, over all the questions (the final call's tokens; the earlier calls each "
             "answer makes are not counted). "
             f"The gap is widest where a question filters or counts ({len(dated)} questions about the commits made between "
             "two posting dates, or the first one after a version): one Cypher query with a date range does what keyword "
             "search does a page of hits at a time.", ""]
    return rows


MODEL_ORDER = ["gemini-4-neon", "gemini-4-hydrogen"]


def _full_runs() -> list[dict]:
    """The latest saved run of each model that answered every question all three ways (alone, plain search, store)."""
    n = len(json.loads((EVALS / "questions.json").read_text())["questions"])
    latest: dict[str, dict] = {}
    for f in sorted((EVALS / "results").glob("2*.json")):  # budget runs and partial files are left out
        r = json.loads(f.read_text())
        if r.get("budget") or r.get("n") != n or "search" not in r.get("score", {}) or r.get("errors"):
            continue  # a run that stopped at its cap or lost answers is resumed, never shown
        latest[r["route"].split(" on ")[0]] = r  # files sort by time, so the last one wins
    order = lambda m: (MODEL_ORDER.index(m) if m in MODEL_ORDER else len(MODEL_ORDER), m)
    return [latest[m] for m in sorted(latest, key=order)]


def _markdown(reports: list[dict]) -> str:
    def correct(rows, cond):
        return sum(1 for x in rows if x.get(cond, {}).get("correct"))

    models = [r["route"].split(" on ")[0] for r in reports]
    lines = ["# Evaluation results", ""]
    for model, r in zip(models, reports):
        lines.append(f"- **{model}**: run {r['when']} through {r['route']}, {r['n']} questions"
                     + (f", {r['errors']} answers lost to errors (rerun to retry them)" if r.get("errors") else "") + "."
                     + (f" Measured cost: EUR {r['cost']['eur']:.2f} over {r['cost']['calls']} model calls, every call "
                        f"counted (`provenome/spend.py`)." if r.get("cost") else ""))
    lines += ["",
              "Each question is about a fact a model cannot know from training: a value in one arXiv version, a commit count "
              "between two posting dates, a hidden LaTeX draft, another paper's value for the same result. Its answer comes "
              "from the Cypher query kept beside it in `questions.json`, and code grades the model's `FINAL:` line. Each "
              "model answers each question three ways: alone; with **plain search**, the same facts as short text documents "
              "(`provenome/flat.py`: every number with its value in each version, every commit, issue, check and other "
              "papers' reports) behind a keyword search, so it can read everything but follow no relationship; and **with "
              "the Provenome store**, three read-only Cypher tools on the paper's Relate store and the library store. "
              "Questions cover only the stores committed to the repository, so anyone can rerun them with "
              "`python -m provenome.evaluate run` (`PROVENOME_GEMINI_MODEL` picks the model). Every model call is counted "
              "and priced, and a run stops at a euro cap (EUR 2 unless `--max-eur` says otherwise); `--estimate 3` "
              "answers three questions and projects the cost of all of them first.", "",
              "| | All questions | Held out (not HyenaDNA) |", "|---|---|---|"]
    for model, r in zip(models, reports):
        res = r["results"]
        held = [x for x in res if not x["id"].startswith("2306.15794:")]
        for c, label in (("alone", "alone"), ("search", "with plain search"), ("with_store", "with the Provenome store")):
            lines.append(f"| {model} {label} | {correct(res, c)} of {len(res)} | {correct(held, c)} of {len(held)} |")
    lines += ["", "HyenaDNA is the paper Provenome and its prompts were developed on; the held-out column leaves its "
              "questions out.", ""]
    for model, r in zip(models, reports):
        res = r["results"]
        lines += _effort(res, model)
        lines += [f"## Every answer: {model}", "",
                  "| Question | Expected | Alone | Plain search | With the store |", "|---|---|---|---|---|"]
        for x in res:
            exp = ", ".join(map(str, x["expected"])) if isinstance(x["expected"], list) else str(x["expected"])

            def mark(c):
                if c not in x:
                    return "not run"
                return "error" if x[c].get("error") else ("right" if x[c]["correct"] else "wrong") + f" ({x[c]['final'] or 'no answer'})"
            lines.append(f"| {x['id']} | {exp} | {mark('alone')} | {mark('search')} | {mark('with_store')} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m provenome.evaluate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sub.add_parser("report", help="rewrite evals/RESULTS.md from the saved runs; calls no model")
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int)
    r.add_argument("--papers", nargs="*")
    r.add_argument("--workers", type=int, default=3)
    r.add_argument("--max-eur", type=float, default=2.0,
                   help="stop starting model calls once the run has spent this many euros (default 2; a full run "
                        "costs more: measure it with --estimate first)")
    r.add_argument("--budget", type=int, metavar="N",
                   help="give plain search and the store the same N queries per answer (results in evals/EQUAL_BUDGET.md)")
    r.add_argument("--estimate", type=int, metavar="N",
                   help="answer only the first N questions, print what they cost and the projected cost of all")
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
    if a.cmd == "report":
        runs = _full_runs()
        (EVALS / "RESULTS.md").write_text(_markdown(runs))
        print(f"evals/RESULTS.md: {', '.join(r['route'].split(' on ')[0] for r in runs)}")
        return 0
    rep = run(a.limit, a.papers, a.workers, a.max_eur, a.estimate, a.budget)
    if rep.get("estimate"):
        return 0
    print(f"\nAlone: {rep['score'].get('alone', '-')} of {rep['n']}. Plain search: {rep['score'].get('search', 0)} of {rep['n']}. "
          f"With the store: {rep['score']['with_store']} of {rep['n']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
