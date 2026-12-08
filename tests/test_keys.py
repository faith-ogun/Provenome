"""Ask runs on a judge's own key (hackathon rules, section 4): a Gemini API key or a Google Cloud project, read from
the environment or .env. No model is called: Google's client is replaced by a stand-in."""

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
    for k in ("PROVENOME_GCP_PROJECT", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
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


def test_a_google_cloud_project_uses_vertex_ai_and_counts_the_call(clean_env):
    clean_env.setenv("PROVENOME_GCP_PROJECT", "judge-project")
    clean_env.setenv("ANTHROPIC_API_KEY", "a-key-in-the-shell")  # an Anthropic key changes nothing: Ask runs on Gemini
    assert ask_module.provider() == "gemini" and "Google Cloud (judge-project)" in ask_module.route_name()
    seen = {}
    chat = SimpleNamespace(send_message=lambda message, config=None: SimpleNamespace(
        function_calls=None, text="Seven.", usage_metadata=SimpleNamespace(prompt_token_count=100, response_token_count=5)))
    from google import genai

    def fake_client(**kw):
        seen.update(kw)
        return SimpleNamespace(chats=SimpleNamespace(create=lambda **k: chat))

    clean_env.setattr(genai, "Client", fake_client)
    meter = Meter()
    r = ask_module.answer("How many nodes?", HYENA, threading.Lock(), meter=meter)
    assert r["answer"] == "Seven." and seen.get("vertexai") and seen.get("project") == "judge-project"
    assert meter.calls == 1 and meter.input == 100
