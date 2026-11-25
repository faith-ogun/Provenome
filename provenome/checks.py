"""Automatic checks on numbers made from other numbers. None of them needs a model or a key.

1. margin       a printed margin such as "87.6 (+3.5)" must equal the cell minus some cell in its row
2. bold         a bold cell must be the best value in its row, in the table's direction
3. claim        "best on N of M" / "all N" in the abstract must match a count over the cited table
4. two-values   one model on one task must not have two values in one version
5. draft        a commented-out table in the source with a value that differs from the printed one
6. changed      values that changed between versions, when the paper gives no erratum or changelog
"""

from __future__ import annotations

import re
from collections import defaultdict

from .models import Cell, MatchedTable

TOL = 0.051


def squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def is_ours(column: str, method: str | None) -> bool:
    c = squash(column)
    if "ours" in c or "proposed" in c:
        return True
    return bool(method) and squash(method) in c


def _close(a: float, b: float, tol: float = TOL) -> bool:
    return abs(a - b) <= tol


def _cell_index(tables: list[MatchedTable]) -> dict[int, str]:
    """id(Cell) -> MatchedNumber.id, so a flagged cell can be tied to its number."""
    idx: dict[int, str] = {}
    for t in tables:
        for n in t.numbers:
            for c in list(n.values.values()) + list(n.drafts.values()):
                idx[id(c)] = n.id
    return idx


def run(tables: list[MatchedTable], claims: list[dict], method: str | None, order: list[str],
        comments: str = "") -> list[dict]:
    out: list[dict] = []
    idx = _cell_index(tables)

    def add(kind, severity, version, title, detail, numbers=(), claims_=(), tables_=()):
        out.append({"id": f"{kind}:{version}:{len(out)}", "kind": kind, "severity": severity, "version": version,
                    "title": title, "detail": detail, "numbers": [n for n in numbers if n],
                    "claims": list(claims_), "tables": list(tables_)})

    for t in tables:
        label = f"Table {t.number}" if t.number else "A table"
        for v, pt in t.versions.items():
            rows: dict[str, list[Cell]] = defaultdict(list)
            for c in pt.cells:
                rows[c.row].append(c)
            for row, cells in rows.items():
                nums = [c for c in cells if c.value is not None]
                # 1. margins
                for c in nums:
                    if c.margin is None:
                        continue
                    tol = 0.15 if float(c.margin).is_integer() else TOL
                    others = [o for o in nums if o is not c]
                    if any(_close(c.value - o.value, c.margin, tol) for o in others):
                        continue
                    if re.search(r"\d\s*%\s*\)", c.text):
                        # "1482.0 (+2.2%)" is usually relative to a baseline, often in another row of the same
                        # column (LoRA's latency table). Its base cannot be pinned down, so it is not a finding.
                        continue
                    diffs = ", ".join(f"{c.value:g} − {o.value:g} = {c.value - o.value:+.1f} ({o.column})" for o in others[:4])
                    add("margin", "fail", v, f"A margin that does not add up: {row}",
                        f"{label}, {v}: {c.column} is printed as {c.text}, but no cell in the row is {c.margin:+g} below it. {diffs}.",
                        [idx.get(id(c))], tables_=[t.key])
            # 2. bold is best, in whichever direction this table bolds: by row or by column
            _bold(add, t, v, pt, label, idx)

    # 3. claims against the table they cite
    by_key = {t.key: t for t in tables}
    for cl in claims:
        t = by_key.get(cl["table"] or "")
        if t is None or cl["version"] not in t.versions:
            continue
        pt = t.versions[cl["version"]]
        ours = [h for h in pt.header if is_ours(h, method)]
        if not ours:
            continue
        lower = bool(t.lower_is_better)
        rows: dict[str, list[Cell]] = defaultdict(list)
        for c in pt.cells:
            if c.value is not None:
                rows[c.row].append(c)
        wins, losses = 0, []
        for row, cells in rows.items():
            mine = [c for c in cells if c.column in ours]
            rest = [c for c in cells if c.column not in ours]
            if not mine or not rest:
                continue
            m = min(c.value for c in mine) if lower else max(c.value for c in mine)
            other = min(c.value for c in rest) if lower else max(c.value for c in rest)
            if (m < other) if lower else (m > other):
                wins += 1
            else:
                beat = next(c for c in rest if _close(c.value, other, 0.001))
                losses.append((row, m, beat, next(c for c in mine if _close(c.value, m, 0.001))))
        compared = wins + len(losses)
        label = f"Table {t.number}" if t.number else "its table"
        ok = (wins >= cl["n"]) if cl["kind"] == "count" else (wins == compared and compared >= cl["m"])
        if not ok or (cl["kind"] == "count" and compared and compared != cl["m"] and abs(compared - cl["m"]) > 0):
            lost = "; ".join(f"{r}: {m:g} against {b.column} {b.value:g}" for r, m, b, _ in losses[:3])
            add("claim", "fail" if not ok else "warn", cl["version"],
                f"A claim its own table {'contradicts' if not ok else 'does not quite match'}",
                f"The {cl['version']} abstract says “{cl['phrase']}”. In {label}, {method or 'the method'} is best on {wins} of {compared} rows."
                + (f" Not best on {lost}." if lost else ""),
                [idx.get(id(x[3])) for x in losses], [cl["id"]], [t.key])

    # 4. one model, two values, within a version: results tables only, one finding per pair of tables
    for v in order:
        seen: dict[tuple[str, str], dict[str, list[tuple[float, str, Cell]]]] = defaultdict(lambda: defaultdict(list))
        for t in tables:
            pt = t.versions.get(v)
            if pt is None or not _is_results(pt.caption):
                continue
            for c in pt.cells:
                if c.value is None:
                    continue
                model = squash(c.column.split(" / ")[0])
                if model:
                    seen[(model, squash(c.row))][t.key].append((c.value, c.column, c))
        pairs: dict[tuple[str, str, str], list[tuple[Cell, list]]] = defaultdict(list)
        for (model, _row), per_table in seen.items():
            keys = list(per_table)
            for i, a in enumerate(keys):
                for b in keys[i + 1:]:
                    av, bv = per_table[a], per_table[b]
                    if len(av) == 1 and not any(_close(av[0][0], x[0]) for x in bv) and _same_metric(by_key[a], by_key[b], v) \
                            and _main_vs_appendix(by_key[a], by_key[b]):
                        pairs[(model, a, b)].append((av[0][2], bv))
        for (model, a, b), hits in pairs.items():
            ta, tb = by_key[a], by_key[b]
            name = hits[0][0].column.split(" / ")[0]
            shared = sum(1 for k, per in seen.items() if k[0] == model and a in per and b in per)
            ex = hits[0]
            add("two-values", "warn", v, f"One model, two sets of numbers: {name} in Tables {ta.number or '?'} and {tb.number or '?'}",
                f"In {v}, {name} has different values in Table {ta.number or '?'} and Table {tb.number or '?'} on {len(hits)} of "
                f"{shared} shared rows. For example {ex[0].row}: {ex[0].value:g} in Table {ta.number or '?'}, "
                f"{', '.join(f'{x[1]} {x[0]:g}' for x in ex[1])} in Table {tb.number or '?'}.",
                [idx.get(id(c)) for c, _ in hits] + [idx.get(id(x[2])) for _, bv in hits for x in bv], tables_=[a, b])

    # 5. hidden drafts that differ from what was printed: one finding per draft table
    for t in tables:
        for v in t.drafts:
            diff = [(n, n.drafts[v], n.values.get(v)) for n in t.numbers
                    if v in n.drafts and n.drafts[v].value is not None and n.values.get(v) is not None
                    and n.values[v].value is not None and not _close(n.values[v].value, n.drafts[v].value)]
            if not diff:
                continue
            prev = order[order.index(v) - 1] if v in order and order.index(v) > 0 else None
            # The telling cells: the draft matches neither the printed value nor the previous version's.
            odd = [(n, d, p) for n, d, p in diff
                   if not (prev and prev in n.values and n.values[prev].value is not None and _close(n.values[prev].value, d.value))]
            lead = odd[0] if odd else diff[0]
            n, d, p = lead
            add("draft", "warn", v, f"A hidden draft of Table {t.number or '?'} disagrees with the printed one",
                f"The {v} LaTeX source keeps a commented-out copy of Table {t.number or '?'}, never printed. {len(diff)} of its cells "
                f"differ from the printed {v} values. {n.row}, {n.column}: the draft reads {d.text}, the printed value is {p.text}"
                + (f", and {prev} printed {n.values[prev].text}." if prev and prev in n.values else "."),
                [x[0].id for x in diff], tables_=[t.key])

    # 5b. whole tables that exist only as commented-out drafts
    for t in tables:
        if t.versions or not t.drafts:
            continue
        v = sorted(t.drafts, key=lambda x: order.index(x) if x in order else 99)[0]
        dt = t.drafts[v]
        nums = [n for n in t.numbers if n.drafts]
        add("hidden-table", "info", v, "A table that was never printed",
            f"The {v} LaTeX source holds a commented-out table with {len(nums)} numbers that appears in no printed version"
            f"{' (' + ', '.join(sorted(t.drafts)) + ')' if len(t.drafts) > 1 else ''}. Its caption: “{(dt.caption or 'no caption')[:220]}”.",
            [n.id for n in nums], tables_=[t.key])

    # 6. values that changed between consecutive versions
    erratum = re.search(r"errat|correct|changelog|updated results|fix|bug|mistake", comments, re.I)
    for a, b in zip(order, order[1:]):
        changed = [n for t in tables for n in t.numbers
                   if a in n.values and b in n.values and n.values[a].value is not None and n.values[b].value is not None
                   and not _close(n.values[a].value, n.values[b].value, 0.001)]
        if changed:
            add("changed", "info" if erratum else "warn", b,
                f"{len(changed)} values changed between {a} and {b}",
                f"{len(changed)} printed values differ between {a} and {b}" +
                (". The arXiv comments mention a correction." if erratum else ", and the paper gives no erratum or changelog."),
                [n.id for n in changed])
    return out


NOT_RESULTS = re.compile(r"hyper-?parameter|setting|configuration|architecture|statistic|runtime|wall.?clock|gpu|"
                         r"dataset (?:size|detail)|number of (?:parameters|samples)|implementation detail", re.I)


def _main_vs_appendix(a: MatchedTable, b: MatchedTable) -> bool:
    """True when one table is in the main text (numbered 4.1) and the other in an appendix (A.4)."""
    na, nb = a.number or "", b.number or ""
    return bool(na and nb) and (na[:1].isdigit() != nb[:1].isdigit())


def _is_results(caption: str) -> bool:
    return not NOT_RESULTS.search(caption or "")


def _bold(add, t: MatchedTable, v: str, pt, label: str, idx: dict) -> None:
    nums = [c for c in pt.cells if c.value is not None]
    bold = [c for c in nums if c.bold]
    if not bold:
        return
    lower = bool(t.lower_is_better)
    by_row: dict[str, list[Cell]] = defaultdict(list)
    by_col: dict[str, list[Cell]] = defaultdict(list)
    for c in nums:
        by_row[c.row].append(c)
        by_col[c.column].append(c)

    def best(group: list[Cell]) -> float:
        return min(c.value for c in group) if lower else max(c.value for c in group)

    row_ok = sum(1 for c in bold if len(by_row[c.row]) > 1 and _close(c.value, best(by_row[c.row]), 0.001))
    col_ok = sum(1 for c in bold if len(by_col[c.column]) > 1 and _close(c.value, best(by_col[c.column]), 0.001))
    groups, axis = (by_row, "row") if row_ok >= col_ok else (by_col, "column")
    if max(row_ok, col_ok) < 0.6 * len(bold):
        return  # this table's bold means something else (a group, our method), not "best"
    misses = []
    for c in bold:
        g = groups[c.row if axis == "row" else c.column]
        if len(g) < 2 or _close(c.value, best(g), 0.001):
            continue
        misses.append((c, next(o for o in g if _close(o.value, best(g), 0.001))))
    if misses:
        c, w = misses[0]
        add("bold", "info", v, f"{len(misses)} bold cell{'s' if len(misses) > 1 else ''} in {label} {'are' if len(misses) > 1 else 'is'} not the best in {axis}",
            f"{label}, {v}: bold marks the best value in each {axis}, but {len(misses)} bold cell{'s are' if len(misses) > 1 else ' is'} beaten. "
            f"For example {c.row}, {c.column} ({c.text}) against {w.row}, {w.column} ({w.value:g}){' (lower is better)' if lower else ''}. "
            "Papers often bold the best of one group only, so this is worth a look, not an error.",
            [idx.get(id(x)) for x, _ in misses] + [idx.get(id(y)) for _, y in misses], tables_=[t.key])


def _same_metric(a: MatchedTable, b: MatchedTable, v: str) -> bool:
    words = ("accuracy", "f1", "mcc", "auc", "perplexity", "bleu", "rouge", "error", "exact match")
    ca, cb = a.versions[v].caption.lower(), b.versions[v].caption.lower()
    shared = [w for w in words if w in ca and w in cb]
    return bool(shared)
