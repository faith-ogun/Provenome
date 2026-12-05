"""Ask a paper's store a question in plain English.

Claude answers by running Cypher on the paper's Relate store through two read-only tools,
the store's schema and a query, and every query it runs is returned with the answer. The
store is opened read-only, so the agent cannot change it.

Which model, chosen automatically (or set PROVENOME_PROVIDER to "gemini" or "claude"), from the environment or from
.env at the repository root (copy .env.example). Judges bring their own key (hackathon rules, section 4):
- Claude Opus 5.5 (claude-opus-5-5) through the Anthropic API when ANTHROPIC_API_KEY is set.
- Gemini (gemini-4-neon) through the Gemini API when GEMINI_API_KEY (or GOOGLE_API_KEY) is set: a key from
  Google AI Studio.
- Gemini on your own Google Cloud project (Vertex AI) when PROVENOME_GCP_PROJECT is set, using the Google sign-in
  already on the machine (`gcloud auth application-default login`). The hosted copy runs this way.
PROVENOME_GEMINI_MODEL picks another Gemini model. Everything else in Provenome works with no model at all.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import anthropic
from anthropic import beta_tool

from .spend import ANSWER_CAP_EUR, Meter, OverBudget, count_gemini

MODEL = "claude-opus-5-5"
GEMINI_MODEL = "gemini-4-neon"
GEMINI_TIMEOUT_MS = 120_000  # per request; a tool-using answer makes several
MAX_MODEL_CALLS = 14  # per answer, before one last call with the tools off
SCHEMA_QUERY = ("MATCH (n) UNWIND keys(n) AS k RETURN labels(n)[0] AS label, collect(DISTINCT k) AS properties "
                "UNION ALL MATCH ()-[r]->() UNWIND keys(r) + ['_'] AS k RETURN type(r) AS label, collect(DISTINCT k) AS properties")
ALONE = "You answer questions about machine-learning papers from what you know. If you do not know, say so. Write plain British English."
QUERY_SECONDS = 20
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
- Write plain British English, no em dashes, a short paragraph or a few bullet points.
- When more than ten numbers answer the question, give the count per table and the five largest changes, written as
  "Row: 87.6 in v1, 91.3 in v2 (+3.7)", and say the paper's Numbers page lists the rest. Never list every number.

Other papers: run_library_cypher queries the library store, which links the same result across every paper in the
library. (:Report {{paper, slug, table, row, column, versions, values, scale}})-[:OF]->(:Result {{key, papers}});
(:Report)-[:IN]->(:Paper {{arxiv, title, method}}); (:Report)-[:SAME_RESULT {{verdict, version}}]->(:Report) goes from
another paper's report to the report of the paper that introduced the method, with verdict 'latest' (matches its
latest version), 'earlier' (matches a value a later version changed) or 'different' (a value of its own); values are
as printed, and scale is 100 when a fraction (0.904) is compared with a percentage (90.4). (:Table {{paper, number,
caption}})-[:IN]->(:Paper). This paper's reports: MATCH (r:Report {{paper: '<its arXiv id>'}}). Use it when a question
asks what other papers report."""


SEARCH_SYSTEM = """You answer questions about machine-learning papers from a collection of short text documents: the
paper's numbers (each with its printed value in every arXiv version and any commented-out draft), tables, versions,
commits, issues, checks, checkpoints and notes, and other papers' reports of the same results. Your only tool is
search_text, a keyword search that returns the best-matching documents. Search as often as you need. Answer only from
what the documents say; if they do not hold the answer, say so. Write plain British English."""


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
    if gemini_key() or os.environ.get("PROVENOME_GCP_PROJECT"):
        return "gemini"
    return None


def gemini_key() -> str | None:
    """A Gemini API key (Google AI Studio), which takes precedence over a Google Cloud project."""
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or None


def route_name() -> str:
    p = provider()
    project = os.environ.get("PROVENOME_GCP_PROJECT")
    if p == "gemini":
        model = os.environ.get('PROVENOME_GEMINI_MODEL', GEMINI_MODEL)
        return f"{model} through the Gemini API (your key)" if gemini_key() else f"{model} on Google Cloud ({project})"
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
    """Read-only access to one store, recording every query the agent runs.

    Each query runs in a child process (provenome.cypher) that is stopped after QUERY_SECONDS, because
    Relate has no query timeout and a model can write a query that would run for minutes."""

    def __init__(self, path: Path, lock: threading.Lock):
        self.path, self.lock, self.queries, self.outputs = path, lock, [], []

    def run_library(self, query: str) -> str:
        """The same, on store/library.rl beside the paper's store."""
        library = self.path.parent / "library.rl"
        if not library.exists():
            return json.dumps({"error": "There is no library store yet: it is built when the server starts."})
        return self.run(query, library)

    def run(self, query: str, store: Path | None = None) -> str:
        self.queries.append(("// library store\n" if store else "") + " ".join(query.split()))
        out = self._run(query, store)
        self.outputs.append(out)  # what the model saw: the ledger finds the numbers each query read in it
        return out

    def _run(self, query: str, store: Path | None) -> str:
        try:
            p = subprocess.run([sys.executable, "-m", "provenome.cypher", str(store or self.path)], input=query, cwd=ROOT,
                               capture_output=True, text=True, timeout=QUERY_SECONDS)
        except subprocess.TimeoutExpired:
            return json.dumps({"error": f"The query ran longer than {QUERY_SECONDS} seconds and was stopped. "
                                        "Match from a labelled node, filter with WHERE early, and avoid unconnected patterns."})
        if p.returncode != 0:
            return json.dumps({"error": (p.stderr.strip().splitlines() or ["the query failed"])[-1][:500]})
        return p.stdout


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
    return f"No model is set up. Set ANTHROPIC_API_KEY (Claude), GEMINI_API_KEY (Gemini) or PROVENOME_GCP_PROJECT (Gemini on Google Cloud). ({type(e).__name__}: {e})"


def _answer_gemini(question: str, s: "_Session | None", system_extra: str, search=None, meter: Meter | None = None,
                   max_tools: int | None = None) -> dict:
    """Gemini on Vertex AI. With a session it may call the read-only tools. The tool loop runs here, so every model call
    is counted (spend.py) and the answer stops at its own cost cap, or at the run's when a meter is passed in."""
    import httpx
    from google import genai
    from google.genai import errors, types

    model = os.environ.get("PROVENOME_GEMINI_MODEL", GEMINI_MODEL)
    route = route_name()
    http = types.HttpOptions(timeout=GEMINI_TIMEOUT_MS)  # a hung request fails and is retried
    if gemini_key():  # the Gemini API with a key, as a judge would run it
        c = genai.Client(api_key=gemini_key(), http_options=http)
    else:  # Vertex AI on a Google Cloud project, signed in with gcloud
        c = genai.Client(vertexai=True, project=os.environ["PROVENOME_GCP_PROJECT"],
                         location=os.environ.get("PROVENOME_GCP_REGION", "global"), http_options=http)
    tools: dict = {}
    if search is not None:
        def search_text(query: str, limit: int = 10) -> str:
            """Keyword search over the documents; returns the best matches as JSON.

            Args:
                query: Words to look for, such as a table number, a row or column name, a date or a commit message.
                limit: How many documents to return, at most 25.
            """
            return search.search(query, limit)

        tools, system = {"search_text": search_text}, SEARCH_SYSTEM + system_extra
    elif s is None:
        system = ALONE + system_extra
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

        def run_library_cypher(query: str) -> str:
            """Run one read-only Cypher query on the library store, which links the same result across papers.

            Args:
                query: A Cypher query on Report, Result, Paper and Table nodes. Writes are refused.
            """
            return s.run_library(query)

        tools, system = {f.__name__: f for f in (run_cypher, get_schema, run_library_cypher)}, SYSTEM + system_extra
    cfg = types.GenerateContentConfig(system_instruction=system, tools=list(tools.values()) or None,
                                      automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
    spent = Meter(cap=ANSWER_CAP_EUR, label="This answer")  # every attempt counts, retries included

    def send(chat, message, config=None):
        for m in (meter, spent):
            if m is not None:
                m.check()
        r = chat.send_message(message, config=config) if config is not None else chat.send_message(message)
        count_gemini([meter, spent], model, r)
        return r

    def call(fc) -> str:
        fn = tools.get(fc.name)
        if fn is None:
            return f"There is no tool called {fc.name}."
        try:
            return fn(**dict(fc.args or {}))
        except Exception as e:  # a bad argument goes back to the model as text
            return f"{type(e).__name__}: {e}"

    r = None
    for attempt in range(5):
        try:
            if s is not None:
                s.queries.clear()  # a retried attempt starts its record of queries afresh
                s.outputs.clear()
            if search is not None:
                search.queries.clear()
            chat = c.chats.create(model=model, config=cfg)
            r = send(chat, question)
            calls, used = 1, 0
            while tools and r.function_calls and calls < MAX_MODEL_CALLS:
                parts = []
                for fc in r.function_calls:  # max_tools: the evaluation's equal budget of queries for every arm
                    if max_tools is not None and used >= max_tools:
                        out = "Not run: the budget of queries is used up. Answer from what the earlier queries returned."
                    else:
                        out, used = call(fc), used + 1
                    parts.append(types.Part.from_function_response(name=fc.name, response={"result": out}))
                r = send(chat, parts)
                calls += 1
                if max_tools is not None and used >= max_tools:
                    break
            if tools and (r.function_calls or not (r.text or "").strip()):
                # It used every model call without writing an answer: one last turn, tools off, from what it found.
                last = cfg.model_copy(update={"tool_config": types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(mode="NONE"))})
                r = send(chat, "You have used all your queries. Answer now from what they returned; if they do "
                               "not settle the question, say what they show.", config=last)
            break
        except OverBudget as e:
            if meter is not None and meter.over:
                raise  # the run's cap: the caller stops the whole run
            return {"error": f"Stopped to keep the cost down. {e}.", "queries": s.queries if s else [], "route": route,
                    "usage": _usage(spent, r)}
        except (errors.APIError, httpx.TransportError) as e:
            # Busy, briefly unavailable or not answering: wait and try again (5, 15, 45, 90 seconds), then give up plainly.
            code = getattr(e, "code", None) if isinstance(e, errors.APIError) else type(e).__name__
            if (code in (429, 500, 502, 503, 504) or isinstance(e, httpx.TransportError)) and attempt < 4:
                wait = (5, 15, 45, 90)[attempt]
                print(f"  {route} returned {code}; trying again in {wait} s", file=sys.stderr, flush=True)
                time.sleep(wait)
                continue
            if isinstance(e, httpx.TransportError):
                return {"error": f"{route} did not answer ({code}). Try again in a minute.", "queries": s.queries if s else [], "route": route}
            msg = {429: f"{route} is over its quota. Try again in a minute.",
                   403: f"{route} refused the request: the project may not allow this model.",
                   404: f"{route} does not have the model {model}."}.get(code, f"{route} returned {code}: {e.message}")
            return {"error": msg, "queries": s.queries if s else [], "route": route}
    return {"answer": (r.text or "").strip(), "queries": search.queries if search is not None else (s.queries if s else []),
            "model": model, "route": route, "usage": _usage(spent, r)}


def _usage(spent: Meter, last) -> dict:
    """What one answer used, over every model call it made, and the size of its context when it answered."""
    u = getattr(last, "usage_metadata", None)
    g = lambda k: (getattr(u, k, None) or 0) if u is not None else 0
    return {**spent.summary(), "context": g("prompt_token_count") + (g("response_token_count") or g("candidates_token_count"))}


def answer_by_search(question: str, search, system_extra: str = "", meter: Meter | None = None,
                     max_tools: int | None = None) -> dict:
    """The plain-search comparison: the same facts as text documents (provenome.flat), with keyword search only."""
    if provider() != "gemini":
        return {"error": "The plain-search comparison runs on Gemini (set GEMINI_API_KEY or PROVENOME_GCP_PROJECT).", "queries": []}
    try:
        return _answer_gemini(question, None, system_extra, search=search, meter=meter, max_tools=max_tools)
    except OverBudget:
        raise
    except Exception as e:
        return {"error": f"Could not reach Gemini ({route_name()}): {type(e).__name__}: {e}", "queries": search.queries}


def answer(question: str, path: Path | None = None, lock: threading.Lock | None = None, system_extra: str = "",
           session: "_Session | None" = None, meter: Meter | None = None, max_tools: int | None = None) -> dict:
    """The model's answer. With a store path it may query the store; without one it answers from what it already knows.

    Returns {"answer", "queries", "model", "route"} or {"error", ...}.
    """
    s = session or (_Session(path, lock or threading.Lock()) if path else None)
    if path:
        system_extra = f"\nThis paper's arXiv id is {path.stem.replace('_', '/')}." + system_extra
    if provider() == "gemini":
        try:
            return _answer_gemini(question, s, system_extra, meter=meter, max_tools=max_tools)
        except OverBudget:
            raise
        except Exception as e:  # a missing Google sign-in raises here
            return {"error": f"Could not reach Gemini ({route_name()}): {type(e).__name__}: {e}", "queries": s.queries if s else []}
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
            _count_claude(meter, final)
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

            @beta_tool
            def run_library_cypher(query: str) -> str:
                """Run one read-only Cypher query on the library store, which links the same result across papers.

                Args:
                    query: A Cypher query on Report, Result, Paper and Table nodes. Writes are refused.
                """
                return s.run_library(query)

            runner = c.beta.messages.tool_runner(
                model=MODEL, max_tokens=16000, max_iterations=14, system=SYSTEM + system_extra,
                tools=[run_cypher, get_schema, run_library_cypher], output_config={"effort": "medium"},
                messages=[{"role": "user", "content": question}], **extra,
            )
            for final in runner:  # every message of the tool loop, so each call's usage is counted
                _count_claude(meter, final)
    except Exception as e:  # turned into a message the page can show
        return {"error": _explain(e, route), "queries": s.queries if s else [], "route": route}
    if final.stop_reason == "refusal":
        return {"error": "Claude declined to answer this question.", "queries": s.queries if s else [], "route": route}
    text = "\n".join(b.text for b in final.content if b.type == "text").strip()
    return {"answer": text, "queries": s.queries if s else [], "model": final.model, "route": route,
            "usage": {"context": final.usage.input_tokens + final.usage.output_tokens}}


def _count_claude(meter: Meter | None, message) -> None:
    """Claude's tokens (no euro price is set for Claude in spend.PRICES, so a cap cannot apply to it)."""
    if meter is not None:
        u = message.usage
        meter.add(MODEL, u.input_tokens + (u.cache_read_input_tokens or 0), u.cache_read_input_tokens or 0, u.output_tokens)


def ask(path: Path, lock: threading.Lock, question: str, meter: Meter | None = None) -> dict:
    """Answer from the paper's store; "outputs" holds what each query returned, for the ledger (not sent to the page)."""
    s = _Session(path, lock)
    r = answer(question, path, lock, session=s, meter=meter)
    r["outputs"] = list(s.outputs)
    return r
