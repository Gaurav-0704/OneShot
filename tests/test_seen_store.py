"""
Tests for core/seen_store.py — the cross-run "never show the same job twice"
memory. Backs README claim: a repost under a new id / changed location is still
recognised as already-seen.

Pure stdlib + a temp SQLite file; no network, no API keys.
"""
from pathlib import Path

import pytest

from core.seen_store import SeenStore, content_hash, coarse_key


def _job(title, company, location="", job_id="", url=""):
    return {"title": title, "company": company, "location": location,
            "job_id": job_id, "url": url}


def test_content_hash_normalizes_case_and_punctuation():
    a = content_hash(_job("Senior  Backend Engineer", "Acme, Inc.", "Austin, TX"))
    b = content_hash(_job("senior backend engineer", "acme inc", "austin tx"))
    assert a == b, "content_hash must be insensitive to case/punctuation/whitespace"


def test_coarse_key_ignores_location_but_content_hash_does_not():
    j1 = _job("Data Engineer", "Globex", "New York, NY")
    j2 = _job("Data Engineer", "Globex", "Remote, US")
    assert coarse_key(j1) == coarse_key(j2), "coarse_key must ignore location"
    assert content_hash(j1) != content_hash(j2), "content_hash must include location"


def test_split_new_all_new_on_empty_store(tmp_path: Path):
    store = SeenStore(tmp_path / "seen.sqlite")
    jobs = [_job("A", "X", job_id="1"), _job("B", "Y", job_id="2")]
    new, stats = store.split_new(jobs)
    assert stats == {"seen": 0, "reposts": 0, "new": 2}
    assert len(new) == 2


def test_recorded_jobs_are_not_new_again(tmp_path: Path):
    store = SeenStore(tmp_path / "seen.sqlite")
    jobs = [_job("A", "X", location="Austin, TX", job_id="1")]
    store.record(jobs)
    new, stats = store.split_new(jobs)
    assert stats["seen"] == 1
    assert stats["new"] == 0
    assert new == []


def test_repost_with_new_id_and_location_is_caught(tmp_path: Path):
    """Same title+company, but a fresh job_id, fresh url and changed location —
    the exact repost pattern the coarse_key is meant to kill."""
    store = SeenStore(tmp_path / "seen.sqlite")
    store.record([_job("ML Engineer", "Initech",
                       location="San Francisco, CA", job_id="orig-1",
                       url="https://boards.example.com/orig-1")])

    repost = _job("ML Engineer", "Initech",
                  location="Remote, US", job_id="brand-new-42",
                  url="https://boards.example.com/brand-new-42")
    new, stats = store.split_new([repost])
    assert stats["reposts"] == 1, "coarse_key should classify this as a repost"
    assert stats["new"] == 0
    assert new == []


def test_genuinely_new_job_still_surfaces(tmp_path: Path):
    store = SeenStore(tmp_path / "seen.sqlite")
    store.record([_job("ML Engineer", "Initech", job_id="1")])
    new, stats = store.split_new([_job("Platform Engineer", "Umbrella", job_id="9")])
    assert stats["new"] == 1
    assert len(new) == 1


def test_same_job_id_is_seen_even_if_text_changes(tmp_path: Path):
    store = SeenStore(tmp_path / "seen.sqlite")
    store.record([_job("Old Title", "Acme", job_id="stable-id")])
    # Title rewritten but board id identical → still seen.
    new, stats = store.split_new([_job("New Shiny Title", "Acme", job_id="stable-id")])
    assert stats["seen"] == 1
    assert stats["new"] == 0
