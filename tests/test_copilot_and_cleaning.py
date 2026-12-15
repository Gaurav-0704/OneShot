"""
Tests for the deterministic parts of the Copilot and text-cleaning stages
(core/copilot.py, core/text_clean.py). No LLM calls.
"""
from core import copilot
from core.text_clean import clean


# ── Fabrication guardrail ─────────────────────────────────────────────────────

def test_guardrail_flags_invented_years():
    profile = "Python developer with 5 years of experience."
    assert copilot._guardrail("I have 7 years of Python.", profile) is True


def test_guardrail_accepts_years_present_in_profile():
    profile = "Python developer with 5+ years of experience."
    assert copilot._guardrail("I have 5 years of Python.", profile) is False


def test_guardrail_not_fooled_by_substring_numbers():
    # "5" appears inside "15 years" and "2015" but the claim is still invented.
    profile = "Joined in 2015. Team has 15 years of combined experience."
    assert copilot._guardrail("I have 5 years of Python.", profile) is True


def test_guardrail_ignores_answers_without_year_claims():
    assert copilot._guardrail("I enjoy distributed systems.", "") is False


# ── Confidence and parsing helpers ────────────────────────────────────────────

def test_composite_confidence_is_bounded():
    for source in ("cached", "adapted", "generated"):
        for conf in (-50, 0, 100, 500):
            score = copilot._composite_confidence(source, 1.5, "yes_no", conf)
            assert 0 <= score <= 100


def test_parse_copilot_json_strips_fences_and_prose():
    assert copilot._parse_copilot_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert copilot._parse_copilot_json('Sure! {"a": 2} hope that helps') == {"a": 2}
    assert copilot._parse_copilot_json("not json") == {}


def test_classify_question_heuristics_need_no_llm():
    copilot._classify_cache.clear()
    assert copilot.classify_question("Are you authorized to work in the US?") == "yes_no"
    assert copilot.classify_question("How many years of Kafka experience do you have?") == "numeric"


# ── Deterministic text cleaning ───────────────────────────────────────────────

def test_clean_strips_markdown_and_placeholders_in_cover_letters():
    text = "**Dear** team,\n\nI am [YOUR COMPANY] keen.\n\n\n\nThanks {{name}}"
    out = clean(text, kind="cover")
    assert "**" not in out
    assert "[YOUR COMPANY]" not in out
    assert "{{name}}" not in out
    assert "\n\n\n" not in out


def test_clean_limits_em_dashes_per_paragraph():
    text = "a — b — c — d — e"
    assert clean(text, kind="cover").count("—") == 2


def test_clean_handles_empty_input():
    assert clean("", kind="resume") == ""
