"""Ask runs on a judge's own key (hackathon rules, section 4): a Gemini API key or an Anthropic key, read from the
environment or .env. No model is called: Google's and Anthropic's clients are replaced by stand-ins."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from provenome import ask as ask_module
from provenome.spend import Meter

HYENA = Path(__file__).resolve().parent.parent / "store" / "2306.15794.rl"


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.setattr(ask_module, "load_env", lambda: None)  # ignore this machine's .env
    for k in ("PROVENOME_PROVIDER", "PROVENOME_GCP_PROJECT", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
              "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_no_key_means_no_model(clean_env):
    assert ask_module.provider() is None


def test_a_gemini_api_key_uses_the_gemini_api(clean_env):
    clean_env.setenv("GEMINI_API_KEY", "judge-key")
    assert ask_module.provider() == "gemini" and "Gemini API" in ask_module.route_name()
    seen = {}
    chat = SimpleNamespace(send_message=lambda message, config=None: SimpleNamespace(
        function_calls=None, text="Seven.", usage_metadata=SimpleNamespace(prompt_token_count=100, response_token_count=5)))
    from google import genai

    def fake_client(**kw):
        seen.update(kw)
        return SimpleNamespace(chats=SimpleNamespace(create=lambda **k: chat))

    clean_env.setattr(genai, "Client", fake_client)
    r = ask_module.answer("How many nodes?")
    assert r["answer"] == "Seven." and seen.get("api_key") == "judge-key" and not seen.get("vertexai")


def test_an_anthropic_key_uses_claude_and_counts_every_call(clean_env):
    clean_env.setenv("ANTHROPIC_API_KEY", "judge-key")
    assert ask_module.provider() == "claude"

    def message(text, inp, out):
        return SimpleNamespace(usage=SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0),
                               content=[SimpleNamespace(type="text", text=text)] if text else [],
                               stop_reason="end_turn", model="claude-opus-5-5")

    runner_kw = {}

    def tool_runner(**kw):
        runner_kw.update(kw)
        return iter([message("", 1000, 40), message("Seven.", 1500, 60)])

    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(tool_runner=tool_runner)))
    clean_env.setattr(ask_module, "client", lambda: (fake, {}, "Anthropic API"))
    meter = Meter()
    r = ask_module.answer("How many nodes?", HYENA, threading.Lock(), meter=meter)
    assert r["answer"] == "Seven." and runner_kw["model"] == "claude-opus-5-5" and runner_kw["max_iterations"] == 14
    assert meter.calls == 2 and meter.input == 2500 and meter.output == 100
