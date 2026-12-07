"""Every model call is counted and priced, and a run stops at its cost cap (provenome/spend.py, provenome/ask.py).

No model is called: a stand-in for Google's client returns responses with the usage fields Vertex AI reports.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from provenome import ask as ask_module
from provenome.spend import PRICES, Meter, OverBudget, count_gemini

NEON = PRICES["gemini-4-neon"]


def usage(prompt, cached, response, thoughts):
    return SimpleNamespace(prompt_token_count=prompt, cached_content_token_count=cached, response_token_count=response,
                           thoughts_token_count=thoughts, tool_use_prompt_token_count=0)


def test_meter_prices_cached_input_and_thinking():
    m = Meter()
    count_gemini([m], "gemini-4-neon", SimpleNamespace(usage_metadata=usage(1000, 400, 10, 50)))
    assert (m.calls, m.input, m.cached, m.output) == (1, 1000, 400, 60)
    assert m.eur == pytest.approx(600 * NEON["input"] + 400 * NEON["cached"] + 60 * NEON["output"])


def test_meter_stops_at_its_cap():
    m = Meter(cap=0.01, label="Test run")
    m.check()
    m.add("gemini-4-neon", 10_000, 0, 0)  # EUR 0.027: past the cap
    with pytest.raises(OverBudget, match="Test run reached its cap"):
        m.check()


class FakeChat:
    """Answers with one tool call, then with text, each response carrying its own usage."""

    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    def send_message(self, message, config=None):
        self.sent.append(message)
        return self.replies.pop(0)


def fake_client(monkeypatch, chat):
    from google import genai
    monkeypatch.setattr(genai, "Client", lambda **kw: SimpleNamespace(chats=SimpleNamespace(create=lambda **k: chat)))
    monkeypatch.setenv("PROVENOME_GCP_PROJECT", "test-project")


def replies():
    call = SimpleNamespace(name="run_cypher", args={"query": "MATCH (n) RETURN count(n) AS n"})
    return [SimpleNamespace(function_calls=[call], text=None, usage_metadata=usage(1000, 0, 10, 50)),
            SimpleNamespace(function_calls=None, text="Seven.", usage_metadata=usage(1500, 1000, 100, 20))]


def session():
    s = SimpleNamespace(queries=[], outputs=[])
    s.run = lambda q: (s.queries.append(q), '[{"n": 7}]')[1]
    s.run_library = s.run
    return s


def test_every_call_of_an_answer_is_counted(monkeypatch):
    chat = FakeChat(replies())
    fake_client(monkeypatch, chat)
    run = Meter()
    r = ask_module._answer_gemini("How many nodes?", session(), "", meter=run)
    assert r["answer"] == "Seven." and r["queries"] == ["MATCH (n) RETURN count(n) AS n"]
    u = r["usage"]
    assert (u["calls"], u["input"], u["cached"], u["output"]) == (2, 2500, 1000, 180)
    assert u["eur"] == pytest.approx(1500 * NEON["input"] + 1000 * NEON["cached"] + 180 * NEON["output"], abs=1e-4)
    assert run.calls == 2 and u["context"] == 1600


def test_a_run_past_its_cap_stops_before_the_next_call(monkeypatch):
    chat = FakeChat(replies())
    fake_client(monkeypatch, chat)
    run = Meter(cap=0.001, label="This evaluation run")  # the first call alone costs more
    with pytest.raises(OverBudget):
        ask_module._answer_gemini("How many nodes?", session(), "", meter=run)
    assert len(chat.sent) == 1  # the second call was never made


def test_one_answer_stops_at_its_own_cap(monkeypatch):
    chat = FakeChat(replies())
    fake_client(monkeypatch, chat)
    monkeypatch.setattr(ask_module, "ANSWER_CAP_EUR", 0.001)
    r = ask_module._answer_gemini("How many nodes?", session(), "")
    assert "Stopped to keep the cost down" in r["error"] and len(chat.sent) == 1


def test_an_equal_budget_stops_the_queries(monkeypatch):
    """With max_tools=1 the model runs one query, is told the budget is spent, and must answer from what it has."""
    call = SimpleNamespace(name="run_cypher", args={"query": "MATCH (n) RETURN count(n) AS n"})
    asks_again = SimpleNamespace(function_calls=[call], text=None, usage_metadata=usage(1200, 0, 10, 0))
    chat = FakeChat([replies()[0], asks_again, SimpleNamespace(function_calls=None, text="Seven.", usage_metadata=usage(1300, 0, 5, 0))])
    fake_client(monkeypatch, chat)
    s = session()
    r = ask_module._answer_gemini("How many nodes?", s, "", max_tools=1)
    assert r["answer"] == "Seven." and len(s.queries) == 1 and len(chat.sent) == 3


def test_hydrogen_is_priced_below_neon():
    """Both evaluation models have a price, so a run's cap counts every call."""
    h = PRICES["gemini-4-hydrogen"]
    assert set(h) == {"input", "cached", "output"} and h["input"] < NEON["input"] and h["output"] < NEON["output"]
