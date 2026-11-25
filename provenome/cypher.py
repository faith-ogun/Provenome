"""Run one read-only Cypher query on a store and print the rows as JSON.

Ask runs every query the model writes through this module in a child process, because Relate has no
query timeout: a query that would run for minutes (a cartesian product, say) is stopped from outside.

  echo "MATCH (n:Number) RETURN count(n)" | python -m provenome.cypher store/2306.15794.rl
"""

from __future__ import annotations

import json
import sys

import relate

MAX_ROWS = 60
MAX_CHARS = 16000


def plain(v):
    if isinstance(v, (relate.Node, relate.Relationship)):
        return {k: plain(x) for k, x in dict(v).items()}
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


def run(path: str, query: str) -> str:
    conn = relate.connect(path, read_only=True)
    try:
        rows = [{k: plain(v) for k, v in dict(r).items()} for r in conn.execute(query)]
    except relate.Error as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"})
    finally:
        conn.close()
    return json.dumps({"rows": rows[:MAX_ROWS], "total_rows": len(rows)}, default=str)[:MAX_CHARS]


if __name__ == "__main__":
    sys.stdout.write(run(sys.argv[1], sys.stdin.read()))
