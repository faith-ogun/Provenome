"""Ask a paper's store a question in plain English.

Claude answers by running Cypher on the paper's Relate store through two read-only tools,
the store's schema and a query, and every query it runs is returned with the answer. The
store is opened read-only, so the agent cannot change it.

Which model, chosen automatically (or set PROVENOME_PROVIDER to "gemini" or "claude"):
- Gemini on Google Cloud (Vertex AI) when PROVENOME_GCP_PROJECT is set (in the environment or in
  .env at the repository root). It uses the Google sign-in already on the machine
  (`gcloud auth application-default login`), so no API key is needed. PROVENOME_GEMINI_MODEL
  picks the model (default gemini-4-neon).
- Claude through the Anthropic API when ANTHROPIC_API_KEY is set (or on Vertex AI with
  PROVENOME_PROVIDER=claude, once Claude is enabled in Model Garden).
Everything else in Provenome works with neither.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import anthropic
import relate
from anthropic import beta_tool

MODEL = "claude-opus-5-5"
GEMINI_MODEL = "gemini-4-neon"
SCHEMA_QUERY = ("MATCH (n) UNWIND keys(n) AS k RETURN labels(n)[0] AS label, collect(DISTINCT k) AS properties "
                "UNION ALL MATCH ()-[r]->() UNWIND keys(r) + ['_'] AS k RETURN type(r) AS label, collect(DISTINCT k) AS properties")
ALONE = "You answer questions about machine-learning papers from what you know. If you do not know, say so. Write plain British English."
MAX_ROWS = 60
ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """The graph: (Paper), (Version {name, n, date}), (Table {key, number, caption, lower_is_better}),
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
Table numbers are on the IN relationship (i.number), per version. Dates are ISO 8601 strings, so
"between two versions" is a string comparison on date."""

SYSTEM = f"""You answer questions about one machine-learning paper using its Provenome graph, a Relate (Cypher) store.

{SCHEMA}

How to answer:
- Look things up with run_cypher before answering. Call get_schema first if a query fails on a name.
- Answer only from what the queries return. If the store does not hold the answer, say so plainly.
- Commits, checkpoints and issues between two versions are candidates for why a number moved, never proven causes.
  Say "the authors do not say why" unless a Note or the paper itself gives a reason.
- Give numbers with their version ("87.6 in v1, 91.3 in v2") and table ("Table 4.1").
- Write plain British English, no em dashes, a short paragraph or a few bullet points."""


def load_env() -> None:
    """Read KEY=VALUE lines from .env at the repository root, without overriding the environment."""
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def provider() -> str | None:
    """'gemini', 'claude', or None when no model is set up."""
    load_env()
    chosen = os.environ.get("PROVENOME_PROVIDER", "").lower()
    if chosen in ("gemini", "claude"):
        return chosen
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "claude"
    if os.environ.get("PROVENOME_GCP_PROJECT"):
        return "gemini"
    return None


def route_name() -> str:
    p = provider()
    project = os.environ.get("PROVENOME_GCP_PROJECT")
    if p == "gemini":
        return f"{os.environ.get('PROVENOME_GEMINI_MODEL', GEMINI_MODEL)} on Google Cloud ({project})"
    if p == "claude":
        return f"{MODEL} on " + (f"Google Cloud ({project})" if project and not os.environ.get("ANTHROPIC_API_KEY") else "the Anthropic API")
    return "no model"


def client() -> tuple[anthropic.Anthropic | anthropic.AnthropicVertex, dict, str]:
    """The Claude client, the extra request options that route supports, and a name for the route."""
    load_env()
    project = os.environ.get("PROVENOME_GCP_PROJECT")
    if project and not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        region = os.environ.get("PROVENOME_GCP_REGION", "global")
        return anthropic.AnthropicVertex(project_id=project, region=region), {}, f"Google Cloud ({project})"
    # The Anthropic API: refusals are retried on a fallback model by the server.
    return anthropic.Anthropic(), {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}, "Anthropic API"


def connected() -> dict:
    """Which model Ask will use (not whether it works). For the UI."""
    return {"route": provider(), "name": route_name()}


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


def _explain(e: Exception, route: str) -> str:
    if isinstance(e, anthropic.AuthenticationError):
        return f"{route} rejected the credentials."
    if isinstance(e, anthropic.PermissionDeniedError) or isinstance(e, anthropic.NotFoundError):
        if route.startswith("Google Cloud"):
            return ("Claude is not switched on for this Google Cloud project yet. In the Google Cloud console, open "
                    "Vertex AI, then Model Garden, find Claude Opus 5.5, and click Enable.")
        return f"{route} refused the request: {getattr(e, 'message', e)}"
    if isinstance(e, anthropic.RateLimitError):
        return f"{route} is rate-limiting requests. Try again in a minute."
    if isinstance(e, anthropic.APIConnectionError):
        return f"Could not reach {route}."
    if isinstance(e, anthropic.APIStatusError):
        return f"{route} returned {e.status_code}: {e.message}"
    return f"No model is set up. Set PROVENOME_GCP_PROJECT (Gemini on Google Cloud) or ANTHROPIC_API_KEY (Claude). ({type(e).__name__}: {e})"


def _answer_gemini(question: str, s: "_Session | None", system_extra: str) -> dict:
    """Gemini on Vertex AI. With a session it may call the two read-only tools; the SDK runs the loop."""
    from google import genai
    from google.genai import errors, types

    project = os.environ["PROVENOME_GCP_PROJECT"]
    model = os.environ.get("PROVENOME_GEMINI_MODEL", GEMINI_MODEL)
    route = route_name()
    c = genai.Client(vertexai=True, project=project, location=os.environ.get("PROVENOME_GCP_REGION", "global"))
    if s is None:
        cfg = types.GenerateContentConfig(system_instruction=ALONE + system_extra)
    else:
        def run_cypher(query: str) -> str:
            """Run one read-only Cypher query on the paper's Relate store and get the rows back as JSON.

            Args:
                query: A Cypher query. Writes are refused because the store is opened read-only.
            """
            return s.run(query)

        def get_schema() -> str:
            """List the node labels, relationship types and property names actually present in this store."""
            return s.run(SCHEMA_QUERY)

        cfg = types.GenerateContentConfig(
            system_instruction=SYSTEM + system_extra, tools=[run_cypher, get_schema],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=14))
    try:
        r = c.chats.create(model=model, config=cfg).send_message(question)
    except errors.APIError as e:
        msg = {429: f"{route} is over its quota. Try again in a minute.",
               403: f"{route} refused the request: the project may not allow this model.",
               404: f"{route} does not have the model {model}."}.get(e.code, f"{route} returned {e.code}: {e.message}")
        return {"error": msg, "queries": s.queries if s else [], "route": route}
    u = r.usage_metadata
    return {"answer": (r.text or "").strip(), "queries": s.queries if s else [], "model": model, "route": route,
            "usage": {"input": getattr(u, "prompt_token_count", None), "output": getattr(u, "candidates_token_count", None)}}


def answer(question: str, path: Path | None = None, lock: threading.Lock | None = None, system_extra: str = "") -> dict:
    """The model's answer. With a store path it may query the store; without one it answers from what it already knows.

    Returns {"answer", "queries", "model", "route"} or {"error", ...}.
    """
    s = _Session(path, lock or threading.Lock()) if path else None
    if provider() == "gemini":
        try:
            return _answer_gemini(question, s, system_extra)
        except Exception as e:  # a missing Google sign-in raises here
            return {"error": f"Could not reach Gemini on Google Cloud: {type(e).__name__}: {e}", "queries": s.queries if s else []}
    try:
        c, extra, route = client()
    except Exception as e:  # a missing Google sign-in raises here
        return {"error": _explain(e, "Claude"), "queries": []}
    try:
        if s is None:
            final = c.beta.messages.create(
                model=MODEL, max_tokens=16000, output_config={"effort": "medium"},
                system=ALONE + system_extra,
                messages=[{"role": "user", "content": question}], **extra,
            )
        else:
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
                return s.run(SCHEMA_QUERY)

            runner = c.beta.messages.tool_runner(
                model=MODEL, max_tokens=16000, max_iterations=14, system=SYSTEM + system_extra,
                tools=[run_cypher, get_schema], output_config={"effort": "medium"},
                messages=[{"role": "user", "content": question}], **extra,
            )
            final = runner.until_done()
    except Exception as e:  # turned into a message the page can show
        return {"error": _explain(e, route), "queries": s.queries if s else [], "route": route}
    if final.stop_reason == "refusal":
        return {"error": "Claude declined to answer this question.", "queries": s.queries if s else [], "route": route}
    text = "\n".join(b.text for b in final.content if b.type == "text").strip()
    return {"answer": text, "queries": s.queries if s else [], "model": final.model, "route": route,
            "usage": {"input": final.usage.input_tokens, "output": final.usage.output_tokens}}


def ask(path: Path, lock: threading.Lock, question: str) -> dict:
    return answer(question, path, lock)
