"""
Tests for llm/client.py — the SINGLE-provider engine (Round 2 change).

Backs the R2 guarantee: the whole engine resolves to exactly one provider
(LLM_PROVIDER, default claude), the two tiers are smart/cheap models of THAT
provider, a wrong-family model override is ignored, and there is no
cross-provider fallback.

No network, no API keys (SDK imports are lazy, inside the call functions).
"""
import importlib

import pytest

import llm.client as client


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("LLM_PROVIDER", "LLM_MODEL", "LLM_MODEL_CHEAP",
                "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    yield


# ── provider selection ────────────────────────────────────────────────────────

def test_default_provider_is_claude():
    assert client._selected_provider() == "claude"

@pytest.mark.parametrize("value,expected", [
    ("openai", "openai"),
    ("gemini", "gemini"),
    ("claude", "claude"),
    ("'gemini'", "gemini"),      # quotes stripped
    ("  OpenAI ", "openai"),     # case + whitespace
    ("nonsense", "claude"),      # invalid → default
])
def test_provider_selection(monkeypatch, value, expected):
    monkeypatch.setenv("LLM_PROVIDER", value)
    assert client._selected_provider() == expected


# ── model resolution: wrong-family override is ignored ────────────────────────

def test_smart_model_defaults_per_provider():
    assert client._get_model("claude") == "claude-sonnet-4-6"
    assert client._get_model("openai") == "gpt-4o"
    assert client._get_model("gemini") == "gemini-2.5-pro"


def test_matching_family_override_is_honored(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-2024-11-20")
    assert client._get_model("openai") == "gpt-4o-2024-11-20"


def test_wrong_family_override_is_ignored(monkeypatch):
    # Selected provider is claude but the override is an OpenAI model → ignored.
    monkeypatch.setenv("LLM_MODEL", "gpt-4o")
    assert client._get_model("claude") == "claude-sonnet-4-6"

    monkeypatch.setenv("LLM_MODEL_CHEAP", "gemini-2.5-flash")
    assert client._get_cheap_model("claude") == "claude-haiku-4-5-20251001"


# ── missing / placeholder keys raise a clear error ────────────────────────────

def test_missing_key_raises(monkeypatch):
    with pytest.raises(RuntimeError, match="No API key"):
        client._get_api_key("claude")


def test_placeholder_key_rejected(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-...")
    with pytest.raises(RuntimeError, match="placeholder"):
        client._get_api_key("claude")


# ── the cross-provider fallback really is gone ────────────────────────────────

def test_no_cross_provider_fallback_symbols():
    for removed in ("_dispatch_with_fallback", "_CHEAP_ORDER", "_SMART_ORDER"):
        assert not hasattr(client, removed), (
            f"{removed} should have been removed in the single-provider refactor")
