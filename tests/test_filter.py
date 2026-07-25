"""
Tests for core/filter.py geo-bounding + JSON salvage.

- Geo filter backs README claim #5: a US search never leaks China / Hong Kong
  "remote" roles, while ambiguous bare-"Remote" is kept.
- JSON salvage backs README claim #6: partial/truncated batch responses still
  yield the fully-formed entries instead of throwing the whole run away.

No network, no API keys. (core.filter imports llm.client/llm.prompts, which do
not import any SDK or read keys at module load.)
"""
import pytest

from core.filter import (
    _detect_country,
    apply_location_filter,
    _salvage_entries,
    _parse_json_loose,
)


# ── _detect_country ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("location,expected", [
    ("San Francisco, CA", "united states"),
    ("New York, NY", "united states"),
    ("Austin, TX, United States", "united states"),
    ("London, United Kingdom", "united kingdom"),
    ("Hong Kong", "hong kong"),
    ("Shenzhen, China", "china"),
    ("Bengaluru, India", "india"),
    ("Remote", None),
    ("", None),
    (None, None),
])
def test_detect_country(location, expected):
    assert _detect_country(location) == expected


# ── apply_location_filter ─────────────────────────────────────────────────────

def _jobs():
    return [
        {"title": "US role", "location": "Austin, TX"},
        {"title": "Ambiguous remote", "location": "Remote"},
        {"title": "HK leak", "location": "Hong Kong"},
        {"title": "China leak", "location": "Shenzhen, China"},
    ]


def test_us_search_drops_foreign_keeps_us_and_ambiguous_remote():
    kept = apply_location_filter(_jobs(), {"allowed_countries": ["United States"]})
    titles = {j["title"] for j in kept}
    assert titles == {"US role", "Ambiguous remote"}
    assert "HK leak" not in titles and "China leak" not in titles


def test_worldwide_scope_bypasses_filter():
    kept = apply_location_filter(
        _jobs(), {"allowed_countries": ["United States"], "remote_scope": "worldwide"})
    assert len(kept) == 4


def test_empty_allowed_countries_disables_filter():
    kept = apply_location_filter(_jobs(), {"allowed_countries": []})
    assert len(kept) == 4


# ── _salvage_entries (truncated batch response) ───────────────────────────────

def test_salvage_pulls_complete_entries_from_truncated_json():
    raw = (
        '{"scores": ['
        '{"id": "1", "score": 8, "reason": "strong python match"},'
        '{"id": "2", "score": 5, "reason": "partial overlap"},'
        '{"id": "3", "score": 7, "reaso'          # cut off mid-object
    )
    entries = _salvage_entries(raw)
    assert [e["id"] for e in entries] == ["1", "2"]
    assert entries[0]["score"] == 8 and isinstance(entries[0]["score"], int)
    assert entries[1]["reason"] == "partial overlap"


def test_salvage_returns_empty_on_garbage():
    assert _salvage_entries("not json at all") == []


# ── _parse_json_loose (fences + trailing-comma repair) ────────────────────────

def test_parse_json_loose_plain():
    assert _parse_json_loose('{"a": 1}') == {"a": 1}


def test_parse_json_loose_strips_code_fence():
    assert _parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_loose_repairs_trailing_comma():
    assert _parse_json_loose('{"a": 1, "b": 2,}') == {"a": 1, "b": 2}


def test_parse_json_loose_returns_none_on_empty():
    assert _parse_json_loose("") is None
