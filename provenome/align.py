"""Matching: the same table, row, column and number across a paper's versions.

`match_tables(by_version, order)` takes each version's ParsedTables (printed and drafts) and
returns one MatchedTable per table, newest version first in naming:

- Tables are matched by the same `\\label`, then by caption, header, row and value overlap. Each
  table is used once per version. Drafts (commented-out tables) attach to the best match as
  `drafts[version]`; a draft that matches nothing gets a MatchedTable of its own.
- Rows match on normalised label, then fuzzy (ratio 90 or more), then on values.
- Columns match on normalised header, then on values (a column whose values equal another
  version's column on at least 80% of shared rows is the same column, even when renamed),
  then fuzzy. The stable name of a row or column is the one in the latest version.
- One MatchedNumber per (row, column) with a numeric value in at least one version.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from rapidfuzz import fuzz

from .models import Cell, MatchedNumber, MatchedTable, ParsedTable

TABLE_THRESHOLD = 45.0      # out of 150; see _similarity
ROW_FUZZ = 90
COL_FUZZ = 85
VALUE_SHARE = 0.8


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").lower()
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[\W_]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _same(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def _jaccard(a: set, b: set) -> float:
    a, b = a - {""}, b - {""}
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _values(t: ParsedTable) -> Counter:
    return Counter(round(c.value, 6) for c in t.cells if c.value is not None)


def _similarity(a: ParsedTable, b: ParsedTable) -> float:
    """0 to 150: same label 40 (+10 for the same key), plus up to 100 for content.

    Content weighs caption 25, header 15, rows 20 and values 20, counting only the evidence
    both tables have: two uncaptioned tables of check marks are compared on header and rows.
    """
    score = 0.0
    if a.label and b.label and a.label == b.label:
        score += 40
        if _strip_key(a.key) == _strip_key(b.key):
            score += 10
    elif not a.label and not b.label and _strip_key(a.key) == _strip_key(b.key):
        score += 25                     # same file, same place in it
    parts: list[tuple[float, float]] = []
    ca, cb = _norm(a.caption), _norm(b.caption)
    if ca and cb:
        parts.append((25, fuzz.token_set_ratio(ca, cb) / 100))
    ha, hb = {_norm(h) for h in a.header} - {""}, {_norm(h) for h in b.header} - {""}
    if ha and hb:
        parts.append((15, _jaccard(ha, hb)))
    ra, rb = {_norm(r) for r in a.rows} - {""}, {_norm(r) for r in b.rows} - {""}
    if ra and rb:
        parts.append((20, _jaccard(ra, rb)))
    va, vb = _values(a), _values(b)
    if va and vb:
        shared = sum((va & vb).values())
        parts.append((20, shared / min(sum(va.values()), sum(vb.values()))))
    elif va or vb:
        parts.append((20, 0.0))       # one has numbers, the other none
    if parts:
        weight = sum(w for w, _ in parts)
        score += 100 * sum(w * x for w, x in parts) / weight * min(1.0, weight / 35)
    return score


def _strip_key(key: str) -> str:
    key = key.removeprefix("draft:")
    return re.sub(r"~\d+$", "", key)


def _slug(text: str, limit: int = 60) -> str:
    words = _norm(text).split()
    out = ""
    for w in words:
        if len(out) + len(w) + 1 > limit:
            break
        out = f"{out}-{w}" if out else w
    return out


def _group_key(t: ParsedTable) -> str:
    key = _strip_key(t.key)
    if t.label:
        return key
    suffix = ""
    m = re.search(r"(#\d+)$", key)
    if m and key.count("#") > 1:
        suffix = m.group(1)
    if not _slug(t.caption):
        return key                      # "main.tex#1#2": file, float and tabular
    return _slug(t.caption) + suffix


# ---------------------------------------------------------------------------------------------
# Rows and columns inside one matched table

class _Axis:
    """Stable names on one axis (rows or columns) and each table's mapping onto them."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self.norm: list[str] = []

    def add(self, name: str, version: str) -> str:
        new = name
        if new in self.names:
            new = f"{name} ({version})"
            k = 2
            while new in self.names:
                new = f"{name} ({version}, {k})"
                k += 1
        self.names.append(new)
        self.norm.append(_norm(name))
        return new


def _by_label(items: list[str], axis: _Axis, used: set[str], fuzz_min: int, scorer) -> dict[str, str]:
    """Map items onto axis names: normalised equality, then the best unique fuzzy match."""
    out: dict[str, str] = {}
    for it in items:
        n = _norm(it)
        for name, nn in zip(axis.names, axis.norm):
            if name not in used and nn == n and n:
                out[it] = name
                used.add(name)
                break
    pairs = []
    for it in items:
        if it in out:
            continue
        n = _norm(it)
        for name, nn in zip(axis.names, axis.norm):
            if name in used or not n or not nn:
                continue
            sc = scorer(n, nn)
            if sc >= fuzz_min:
                pairs.append((sc, it, name))
    for sc, it, name in sorted(pairs, key=lambda p: -p[0]):
        if it in out or name in used:
            continue
        out[it] = name
        used.add(name)
    return out


def _by_values(items: list[str], axis: _Axis, used: set[str], mine, theirs, min_shared: int) -> dict[str, str]:
    """Map items onto axis names when their values agree on enough shared positions.

    mine(item) and theirs(name) return {position: value}; positions are stable names on the
    other axis, so this runs after that axis has been matched.
    """
    pairs = []
    for it in items:
        a = mine(it)
        if not a:
            continue
        for name in axis.names:
            if name in used:
                continue
            b = theirs(name)
            shared = [p for p in a if p in b]
            if len(shared) < min_shared:
                continue
            eq = sum(1 for p in shared if _same(a[p], b[p]))
            if eq / len(shared) >= VALUE_SHARE:
                pairs.append((eq / len(shared), eq, it, name))
    out: dict[str, str] = {}
    for _f, _eq, it, name in sorted(pairs, key=lambda p: (-p[0], -p[1])):
        if it in out or name in used:
            continue
        out[it] = name
        used.add(name)
    return out


def _align(group_tables: list[tuple[str, ParsedTable, bool]]) -> tuple[
        list[str], list[str], dict[int, dict[str, str]], dict[int, dict[str, str]]]:
    """Stable rows and columns for one matched table.

    group_tables lists (version, table, is_draft) with the reference table first (the latest
    printed version). Returns (rows, columns, row maps, column maps), the maps indexed like
    group_tables and keyed by the table's own labels.
    """
    rows, cols = _Axis(), _Axis()
    row_maps: dict[int, dict[str, str]] = {}
    col_maps: dict[int, dict[str, str]] = {}
    # values already placed on the stable grid, newest first: (row, col) -> value
    grid: dict[tuple[str, str], float] = {}

    for idx, (version, t, _draft) in enumerate(group_tables):
        cell_vals: dict[tuple[str, str], float] = {}
        for c in t.cells:
            if c.value is not None:
                cell_vals[(c.row, c.column)] = c.value
        if idx == 0:
            row_maps[idx] = {r: rows.add(r, version) for r in t.rows}
            col_maps[idx] = {h: cols.add(h, version) for h in t.header}
        else:
            used_r: set[str] = set()
            used_c: set[str] = set()
            rmap = _by_label(t.rows, rows, used_r, ROW_FUZZ, fuzz.ratio)
            cmap = {}
            # columns: exact header first
            for h in t.header:
                n = _norm(h)
                for name, nn in zip(cols.names, cols.norm):
                    if name not in used_c and n and nn == n:
                        cmap[h] = name
                        used_c.add(name)
                        break

            def col_mine(h: str) -> dict[str, float]:
                return {rmap[r]: v for (r, c), v in cell_vals.items() if c == h and r in rmap}

            def col_theirs(name: str) -> dict[str, float]:
                return {r: v for (r, c), v in grid.items() if c == name}

            left = [h for h in t.header if h not in cmap]
            cmap.update(_by_values(left, cols, used_c, col_mine, col_theirs, 2))
            left = [h for h in t.header if h not in cmap]
            cmap.update(_by_label(left, cols, used_c, COL_FUZZ, fuzz.token_sort_ratio))

            # rows that did not match by label: try their values on the matched columns
            def row_mine(r: str) -> dict[str, float]:
                return {cmap[c]: v for (rr, c), v in cell_vals.items() if rr == r and c in cmap}

            def row_theirs(name: str) -> dict[str, float]:
                return {c: v for (r, c), v in grid.items() if r == name}

            left_r = [r for r in t.rows if r not in rmap]
            if left_r:
                ncols = max(1, len(cmap))
                rmap.update(_by_values(left_r, rows, used_r, row_mine, row_theirs, min(3, max(2, ncols))))
            # one more pass for columns, now that more rows are matched
            left = [h for h in t.header if h not in cmap]
            if left:
                cmap.update(_by_values(left, cols, used_c, col_mine, col_theirs, 2))
            for r in t.rows:
                if r not in rmap:
                    rmap[r] = rows.add(r, version)
            for h in t.header:
                if h not in cmap:
                    cmap[h] = cols.add(h, version)
            row_maps[idx] = rmap
            col_maps[idx] = cmap
        for (r, c), v in cell_vals.items():
            key = (row_maps[idx].get(r), col_maps[idx].get(c))
            if key[0] is not None and key[1] is not None and key not in grid:
                grid[key] = v
    return rows.names, cols.names, row_maps, col_maps


# ---------------------------------------------------------------------------------------------
# Tables

def match_tables(by_version: dict[str, list[ParsedTable]], order: list[str]) -> list[MatchedTable]:
    """One MatchedTable per table across versions. `order` lists versions oldest first."""
    order = [v for v in order if v in by_version] + [v for v in by_version if v not in order]
    if not order:
        return []
    rank = {v: i for i, v in enumerate(order)}

    # groups of printed tables: version -> table
    groups: list[dict[str, ParsedTable]] = []
    for v in reversed(order):
        printed = [t for t in by_version.get(v, []) if not t.commented]
        if not printed:
            continue
        pairs = []
        for ti, t in enumerate(printed):
            for gi, g in enumerate(groups):
                if v in g:
                    continue
                best = max(_similarity(t, other) for other in g.values())
                if best >= TABLE_THRESHOLD:
                    pairs.append((best, ti, gi))
        taken_t: set[int] = set()
        taken_g: set[int] = set()
        for best, ti, gi in sorted(pairs, key=lambda p: -p[0]):
            if ti in taken_t or gi in taken_g:
                continue
            groups[gi][v] = printed[ti]
            taken_t.add(ti)
            taken_g.add(gi)
        for ti, t in enumerate(printed):
            if ti not in taken_t:
                groups.append({v: t})

    # drafts attach to the best-matching group, once per version
    draft_of: list[dict[str, ParsedTable]] = [{} for _ in groups]
    draft_score: list[dict[str, float]] = [{} for _ in groups]
    loose: list[tuple[str, ParsedTable]] = []
    for v in order:
        for d in (t for t in by_version.get(v, []) if t.commented):
            scored = sorted(((max(_similarity(d, o) for o in g.values()), gi) for gi, g in enumerate(groups)),
                            reverse=True)
            placed = False
            for sc, gi in scored:
                if sc < TABLE_THRESHOLD:
                    break
                if v not in draft_of[gi]:
                    draft_of[gi][v] = d
                    draft_score[gi][v] = sc
                    placed = True
                    break
                if sc > draft_score[gi][v]:
                    # the better draft takes the place; the other tries elsewhere later
                    loose.append((v, draft_of[gi][v]))
                    draft_of[gi][v] = d
                    draft_score[gi][v] = sc
                    placed = True
                    break
            if not placed:
                loose.append((v, d))
    # drafts that matched nothing printed: a table of their own (or join another loose draft)
    loose_groups: list[dict[str, ParsedTable]] = []
    for v, d in loose:
        home = None
        for lg in loose_groups:
            if v not in lg and max(_similarity(d, o) for o in lg.values()) >= TABLE_THRESHOLD:
                home = lg
                break
        if home is None:
            loose_groups.append({v: d})
        else:
            home[v] = d

    def sort_key(e: tuple[dict[str, ParsedTable], dict[str, ParsedTable]]) -> tuple[int, int, int]:
        # tables printed in the latest version first, in printed order; then dropped tables
        # (newest first); then drafts that match nothing printed
        printed, drafts = e
        g = printed or drafts
        v = max(g, key=lambda x: rank[x])
        return (0 if printed else 1, -rank[v], g[v].position)

    entries = [(g, draft_of[i]) for i, g in enumerate(groups)] + [({}, lg) for lg in loose_groups]
    entries.sort(key=sort_key)

    out: list[MatchedTable] = []
    used_keys: set[str] = set()
    for printed, drafts in entries:
        try:
            out.append(_build(printed, drafts, order, rank, used_keys))
        except Exception as e:  # one odd table never stops the rest
            any_t = next(iter((printed or drafts).values()))
            mt = MatchedTable(key=_unique(_group_key(any_t), used_keys), number=any_t.number,
                              caption=any_t.caption, lower_is_better=any_t.lower_is_better,
                              versions=dict(printed), drafts=dict(drafts))
            any_t.notes.append(f"matching failed: {type(e).__name__}: {e}")
            out.append(mt)
    return out


def _unique(key: str, used: set[str]) -> str:
    new, k = key, 2
    while new in used:
        new = f"{key}-{k}"
        k += 1
    used.add(new)
    return new


def _build(printed: dict[str, ParsedTable], drafts: dict[str, ParsedTable], order: list[str],
           rank: dict[str, int], used_keys: set[str]) -> MatchedTable:
    pv = sorted(printed, key=lambda v: rank[v], reverse=True)       # newest first
    dv = sorted(drafts, key=lambda v: rank[v], reverse=True)
    ref = printed[pv[0]] if pv else drafts[dv[0]]
    # a table that exists only as a draft says so in its key
    key = _unique(_group_key(ref) if pv else f"draft:{_group_key(ref)}", used_keys)

    seq: list[tuple[str, ParsedTable, bool]] = [(v, printed[v], False) for v in pv]
    seq += [(v, drafts[v], True) for v in dv]
    row_names, col_names, row_maps, col_maps = _align(seq)

    lib = next((printed[v].lower_is_better for v in pv if printed[v].lower_is_better is not None), None)
    if lib is None:
        lib = next((drafts[v].lower_is_better for v in dv if drafts[v].lower_is_better is not None), None)
    mt = MatchedTable(key=key, number=ref.number if pv else None, caption=ref.caption, lower_is_better=lib,
                      versions={v: printed[v] for v in sorted(printed, key=lambda x: rank[x])},
                      drafts={v: drafts[v] for v in sorted(drafts, key=lambda x: rank[x])})
    for idx, (v, _t, is_draft) in enumerate(seq):
        if not is_draft:
            mt.columns[v] = dict(col_maps[idx])
    mt.columns = {v: mt.columns[v] for v in sorted(mt.columns, key=lambda x: rank[x])}

    # numbers
    by_pos: dict[tuple[str, str], MatchedNumber] = {}
    for idx, (v, t, is_draft) in enumerate(seq):
        rmap, cmap = row_maps[idx], col_maps[idx]
        for c in t.cells:
            r, k = rmap.get(c.row), cmap.get(c.column)
            if r is None or k is None:
                continue
            num = by_pos.get((r, k))
            if num is None:
                num = MatchedNumber(id=f"{key}|{r}|{k}", table=key, row=r, column=k)
                by_pos[(r, k)] = num
            target = num.drafts if is_draft else num.values
            if v not in target:
                target[v] = c
    row_ix = {r: i for i, r in enumerate(row_names)}
    col_ix = {c: i for i, c in enumerate(col_names)}
    numbers = [n for n in by_pos.values()
               if any(c.value is not None for c in list(n.values.values()) + list(n.drafts.values()))]
    for n in numbers:
        n.values = {v: n.values[v] for v in sorted(n.values, key=lambda x: rank[x])}
        n.drafts = {v: n.drafts[v] for v in sorted(n.drafts, key=lambda x: rank[x])}
    numbers.sort(key=lambda n: (row_ix.get(n.row, 1 << 30), col_ix.get(n.column, 1 << 30)))
    mt.numbers = numbers
    return mt


def changed(n: MatchedNumber) -> bool:
    """True when the printed value differs between two versions that both print it."""
    vals = [c.value for c in n.values.values() if c.value is not None]
    return any(not _same(vals[0], x) for x in vals[1:])


def draft_differs(n: MatchedNumber) -> bool:
    """True when a draft holds a value that no printed version of the same version shows."""
    for v, d in n.drafts.items():
        if d.value is None:
            continue
        p = n.values.get(v)
        if p is None or p.value is None or not _same(p.value, d.value):
            return True
    return False
