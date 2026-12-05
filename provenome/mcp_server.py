"""Provenome as an MCP server: any agent (Claude Desktop, Claude Code, Gemini CLI, Cursor) can read the library.

  .venv/bin/python -m provenome mcp        stdio; or ./mcp.sh from anywhere

Every tool is read-only and answers from the Relate stores: one per paper (store/<arxiv-id>.rl) and the library
store (store/library.rl) that links the same result across papers. Each answer carries the Cypher it ran, so an
agent can cite its evidence and a person can rerun it. The tools call the same functions as the site's pages.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import api

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

server = MCPServer(
    name="provenome",
    title="Provenome",
    instructions=(
        "Provenome holds the history of every number in the tables of machine-learning papers from arXiv: its value in "
        "each arXiv version, drafts commented out in the LaTeX source, the code's commits and issues between versions, "
        "Hugging Face checkpoints, automatic checks on the paper's own arithmetic, and the same result reported by other "
        "papers. Start with list_papers, find a number with find_numbers, then open its history with number_history. "
        "read_cypher runs your own read-only Cypher on a paper's store (its arXiv id), on 'library', on 'census' (the 93-paper census's library), or on 'ledger' (every "
        "answer Ask has given, with its queries and the numbers they read). Quote the Cypher "
        "each answer carries when you report a finding."
    ),
    version="1.0",
)


def _call(fn, *args) -> Any:
    try:
        return fn(*args)
    except HTTPException as e:
        raise ValueError(str(e.detail)) from None


@server.tool(annotations=READ)
def list_papers() -> dict:
    """Every paper in the library: arXiv id, title, method, versions, how many numbers it prints, how many changed
    between versions, and how many checks fail."""
    return _call(api.papers)


@server.tool(annotations=READ)
def paper_overview(arxiv: str) -> dict:
    """One paper: its versions with dates, counts (numbers, changed, drafted, commits between versions, issues,
    checkpoints, rebuilds, checks), its repository, the claims in its abstract and the number with the most to tell."""
    out = _call(api.paper, arxiv)
    out["paper"].pop("abstract", None)
    return out


@server.tool(annotations=READ)
def find_numbers(arxiv: str, text: str, limit: int = 20) -> dict:
    """Numbers in one paper's tables whose row, column or table caption contains every word of `text`
    (case-insensitive), e.g. "coding intergenomic hyenadna". Returns each number's slug for number_history."""
    words = [w.lower() for w in text.split() if w.strip()]
    with api.Store(arxiv) as s:
        rows = s.rows("""
            MATCH (n:Number)-[:OF]->(t:Table)
            WITH n, t, toLower(n.row + ' ' + n.column + ' ' + coalesce(t.caption, '') + ' ' + coalesce(t.number, '')) AS text
            WHERE all(w IN $words WHERE text CONTAINS w)
            RETURN n.slug AS slug, t.number AS table, n.row AS row, n.column AS column, n.first AS first, n.last AS last,
                   n.changed AS changed
            ORDER BY n.changed DESC, table LIMIT $limit""", words=words, limit=max(1, min(limit, 100)))
    return {"numbers": rows, "cypher": s.cypher}


@server.tool(annotations=READ)
def number_history(arxiv: str, slug: str) -> dict:
    """The whole history of one number: its value in each version (with margins and bold), drafts in the LaTeX source,
    the checks that flag it, the commits and checkpoint revisions between the versions where it changed, issues that
    mention its table, any rebuild, and the same result in other papers with how it compares."""
    out = _call(api.number, arxiv, slug)
    out["commits"] = out["commits"][:12]
    out["issues"] = out["issues"][:12]
    out["checkpoints"] = out["checkpoints"][:6]
    return out


@server.tool(annotations=READ)
def paper_checks(arxiv: str) -> dict:
    """The automatic checks on one paper: margins that do not add up, bold that is not the best, abstract claims its
    own tables contradict, hidden drafts that disagree, values that changed between versions without a note."""
    return _call(api.checks, arxiv)


@server.tool(annotations=READ)
def search_library(query: str) -> dict:
    """Every table in every paper whose caption or row and column names match `query` (Relate's full-text index),
    with how many of its numbers other papers also report."""
    return _call(api.library_search, query)


@server.tool(annotations=READ)
def shared_results(limit: int = 30) -> dict:
    """Results reported in two or more papers of the library, each paper's values by version, and whether a value
    matches the paper that introduced the method (latest version, an earlier version, or a value of its own)."""
    out = _call(api.library)
    out["results"] = out["results"][: max(1, min(limit, 200))]
    return out


@server.tool(annotations=READ)
def census_summary() -> dict:
    """What Provenome found across 93 papers (ICLR 2024 orals and DNA language models): how many changed printed
    numbers between arXiv versions, hidden drafts, failing checks, and results shared across papers."""
    out = _call(api.census)
    return {k: out[k] for k in ("all", "by_group", "library", "queries") if k in out}


@server.tool(annotations=READ)
def get_schema(store: str) -> dict:
    """A store's labels with counts and properties, the relationships between them with counts, and example queries.
    `store` is a paper's arXiv id, 'library', 'census' or 'ledger'."""
    return _call(api.schema, store)


@server.tool(annotations=READ)
def read_cypher(store: str, query: str) -> dict:
    """Run one read-only Cypher query on a store (a paper's arXiv id, 'library', 'census' or 'ledger') and return up to 500 rows.
    Relate refuses writes on the read-only connection, and a query is stopped after 20 seconds."""
    return _call(api.run_query, store, api.Query(cypher=query))


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
