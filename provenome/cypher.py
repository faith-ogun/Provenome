"""Run one read-only Cypher query on a store and print the rows as JSON.

Ask and the Explore page's console run every query through this module in a child process, because
Relate has no query timeout: a query that would run for minutes (a cartesian product, say) is stopped
from outside.

  echo "MATCH (n:Number) RETURN count(n)" | python -m provenome.cypher store/2306.15794.rl
  echo "MATCH (n:Number) RETURN n LIMIT 5" | python -m provenome.cypher store/2306.15794.rl --rows 200 --labels
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent
MAX_ROWS = 60
MAX_CHARS = 16000
SECONDS = 20


def plain(v, labels: bool = False):
    """Relate values to JSON. With labels, a node keeps its labels and a relationship its type."""
    if isinstance(v, relate.Node):
        props = {k: plain(x, labels) for k, x in dict(v).items()}
        return {"_labels": list(v.labels), **props} if labels else props
    if isinstance(v, relate.Relationship):
        props = {k: plain(x, labels) for k, x in dict(v).items()}
        return {"_type": v.type, **props} if labels else props
    if hasattr(relate, "Path") and isinstance(v, relate.Path):
        return {"nodes": [plain(n, labels) for n in v.nodes], "relationships": [plain(r, labels) for r in v.relationships]}
    if isinstance(v, dict):
        return {k: plain(x, labels) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x, labels) for x in v]
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def run(path: str, query: str, max_rows: int = MAX_ROWS, labels: bool = False, max_chars: int = MAX_CHARS) -> str:
    conn = relate.connect(path, read_only=True)
    t0 = time.perf_counter()
    try:
        cur = conn.execute(query)
        rows = [{k: plain(v, labels) for k, v in dict(r).items()} for r in cur]
        columns = list(rows[0]) if rows else list(getattr(cur, "columns", None) or [])
    except relate.Error as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"})
    finally:
        conn.close()
    ms = round((time.perf_counter() - t0) * 1000, 1)
    out = {"rows": rows[:max_rows], "total_rows": len(rows), "columns": columns, "ms": ms}
    return json.dumps(out, default=str)[:max_chars]


def isolated(path: Path | str, query: str, max_rows: int = MAX_ROWS, labels: bool = False,
             seconds: int = SECONDS) -> dict:
    """Run the query in a child process that is stopped after `seconds`; always returns a dict."""
    args = [sys.executable, "-m", "provenome.cypher", str(path), "--rows", str(max_rows)] + (["--labels"] if labels else [])
    try:
        p = subprocess.run(args, input=query, cwd=ROOT, capture_output=True, text=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        return {"error": f"The query ran longer than {seconds} seconds and was stopped. "
                         "Match from a labelled node, filter with WHERE early, and avoid unconnected patterns."}
    if p.returncode != 0:
        return {"error": (p.stderr.strip().splitlines() or ["the query failed"])[-1][:500]}
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"error": "The result was too large to return. Add a LIMIT or return fewer columns."}


if __name__ == "__main__":
    argv = sys.argv[1:]
    rows = int(argv[argv.index("--rows") + 1]) if "--rows" in argv else MAX_ROWS
    chars = MAX_CHARS if rows <= MAX_ROWS else 400_000
    sys.stdout.write(run(argv[0], sys.stdin.read(), max_rows=rows, labels="--labels" in argv, max_chars=chars))
