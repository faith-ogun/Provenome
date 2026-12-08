# store

The persistent Relate stores, committed so you can open and query them without running anything else.

| File | What it holds |
|---|---|
| `<arxiv-id>.rl` | One paper's whole history in a single file: every version, table, number, draft, claim, check, commit, issue and checkpoint, and how they connect. Eight papers: 9,833 nodes, 33,331 relationships and 6,593 numbers, 16.8 MB in all. |
| `attachments/<arxiv-id>.json` | Reviewer material that code cannot find, read in when the paper's store is written: HyenaDNA's two laptop rebuilds and nine notes checked by hand, each naming its source (the hand check and the rebuild's run logs are in [`evidence/hyenadna/`](../evidence/hyenadna/)). |
| `answers/<arxiv-id>.json` | Ask answers saved with the Cypher they ran. The site shows them when no model key is set. |
| `library.rl`, `ledger.rl` | Built from the files above when the server starts, in under a second, so they are not committed: the same result across papers, and every Ask answer with the numbers it read. |

Open a store yourself, read-only:

```bash
.venv/bin/python -c "import relate; c = relate.connect('store/2306.15794.rl', read_only=True); print([dict(r) for r in c.execute('MATCH (n:Number) WHERE n.changed RETURN count(n) AS changed')])"
```

Or browse it in Neo4j Browser with Relate's command-line tool: `relate serve --database store/2306.15794.rl --bolt 7687 --read-only`, then connect https://browser.neo4j.io to `neo4j://127.0.0.1:7687`.

Rebuild a paper's store with `.venv/bin/python -m provenome ingest <arxiv-id>`. The pipeline writes a fresh file and renames it into place, so a store is never half written. The graph model is in [`docs/SPEC.md`](../docs/SPEC.md).
