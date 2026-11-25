"""Ask a paper's store a question in plain English.

Claude answers by running Cypher on the paper's Relate store through two read-only tools,
the store's schema and a query, and every query it runs is returned with the answer. The
store is opened read-only, so the agent cannot change it. Needs Anthropic credentials
(ANTHROPIC_API_KEY or an `ant auth login` profile); everything else in Provenome works
without them.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import anthropic
import relate
from anthropic import beta_tool

MODEL = "claude-opus-5-5"
MAX_ROWS = 60

SYSTEM = """You answer questions about one machine-learning paper using its Provenome graph, a Relate (Cypher) store.

The graph: (Paper), (Version {name, n, date}), (Table {key, number, caption, lower_is_better}),
(Number {id, slug, row, column, ours, first, last, changed, has_draft}), (Claim {phrase, text, version, kind, n, m}),
(Check {kind, severity, version, title, detail}), (Repo {url}), (Commit {sha, short, date, message, author}), (File {path}),
(Issue {number, title, state, created, reproduce, url}), (Checkpoint {id, created, revisions}), (Revision {date, title}),
(Rebuild {final, best, seeds, machine, date}), (Note {title, text, source, author}).
Relationships: (Version)-[:OF]->(Paper), (Table)-[:IN {number, caption, file}]->(Version), (Number)-[:OF]->(Table),
(Number)-[:VALUE_IN {value, text, bold, margin}]->(Version), (Number)-[:DRAFT_IN {value, text, file}]->(Version),
(Claim)-[:IN]->(Version), (Claim)-[:CITES]->(Table), (Check)-[:FLAGS]->(Number|Claim), (Check)-[:ABOUT]->(Table),
(Repo)-[:CODE_FOR]->(Paper), (Commit)-[:IN]->(Repo), (Commit)-[:TOUCHES]->(File), (Issue)-[:IN]->(Repo),
(Issue)-[:MENTIONS]->(Table), (Checkpoint)-[:LINKED_FROM]->(Repo), (Checkpoint)-[:REVISION]->(Revision),
(Rebuild)-[:REBUILDS]->(Number), (Rebuild)-[:USED]->(Checkpoint|Commit), (Note)-[:ABOUT]->(anything).
Dates are ISO 8601 strings, so "between two versions" is a string comparison on date.

How to answer:
- Look things up with run_cypher before answering. Call get_schema first if a query fails on a name.
- Answer only from what the queries return. If the store does not hold the answer, say so plainly.
- Commits, checkpoints and issues between two versions are candidates for why a number moved, never proven causes.
  Say "the authors do not say why" unless a Note or the paper itself gives a reason.
- Give numbers with their version ("87.6 in v1, 91.3 in v2") and table ("Table 4.1").
- Write plain British English, no em dashes, a short paragraph or a few bullet points."""


class _Session:
    """Read-only access to one store, recording every query the agent runs."""

    def __init__(self, path: Path, lock: threading.Lock):
        self.path, self.lock, self.queries = path, lock, []

    def run(self, query: str) -> str:
        self.queries.append(" ".join(query.split()))
        with self.lock:
            conn = relate.connect(str(self.path), read_only=True)
            try:
                rows = [{k: _plain(v) for k, v in dict(r).items()} for r in conn.execute(query)]
            except relate.Error as e:
                return json.dumps({"error": f"{type(e).__name__}: {e}"})
            finally:
                conn.close()
        out = json.dumps({"rows": rows[:MAX_ROWS], "total_rows": len(rows)}, default=str)
        return out[:16000]


def _plain(v):
    if isinstance(v, (relate.Node, relate.Relationship)):
        return {k: _plain(x) for k, x in dict(v).items()}
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def ask(path: Path, lock: threading.Lock, question: str) -> dict:
    """Returns {"answer", "queries"} or {"error"} when Claude cannot be reached."""
    s = _Session(path, lock)

    @beta_tool
    def run_cypher(query: str) -> str:
        """Run one read-only Cypher query on the paper's Relate store and get the rows back as JSON.

        Args:
            query: A Cypher query. Writes are refused because the store is opened read-only.
        """
        return s.run(query)

    @beta_tool
    def get_schema() -> str:
        """List the node labels, relationship types and property names actually present in this store."""
        return s.run("MATCH (n) UNWIND keys(n) AS k RETURN labels(n)[0] AS label, collect(DISTINCT k) AS properties "
                     "UNION ALL MATCH ()-[r]->() UNWIND keys(r) + ['_'] AS k "
                     "RETURN type(r) AS label, collect(DISTINCT k) AS properties")

    try:
        client = anthropic.Anthropic()
        runner = client.beta.messages.tool_runner(
            model=MODEL,
            max_tokens=16000,
            max_iterations=12,
            system=SYSTEM,
            tools=[run_cypher, get_schema],
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": question}],
        )
        final = runner.until_done()
    except anthropic.AuthenticationError:
        return {"error": "Anthropic rejected the credentials. Check ANTHROPIC_API_KEY.", "queries": s.queries}
    except anthropic.APIConnectionError:
        return {"error": "Could not reach the Anthropic API.", "queries": s.queries}
    except anthropic.APIStatusError as e:
        return {"error": f"The Anthropic API returned {e.status_code}: {e.message}", "queries": s.queries}
    except TypeError as e:  # the SDK raises this when no credentials can be found at all
        return {"error": f"No Anthropic credentials found. Set ANTHROPIC_API_KEY to ask in your own words. ({e})", "queries": []}
    if final.stop_reason == "refusal":
        return {"error": "Claude declined to answer this question.", "queries": s.queries}
    text = "\n".join(b.text for b in final.content if b.type == "text").strip()
    return {"answer": text, "queries": s.queries, "model": final.model}
