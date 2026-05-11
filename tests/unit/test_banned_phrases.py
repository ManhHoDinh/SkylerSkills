"""Unit tests for src.validator.banned_phrases (T-412)."""
from __future__ import annotations

from src.validator.banned_phrases import BannedHit, scan_text


def test_scan_text_empty_clean() -> None:
    assert scan_text("") == []


def test_scan_text_clean_prose() -> None:
    assert scan_text("# Clean header\nNo banned content.\nJust prose.") == []


def test_scan_text_flags_todo() -> None:
    hits = scan_text("first line\nTODO: revisit\nlast line\n")
    rules = {h.pattern_id for h in hits}
    assert "todo" in rules
    todo_hit = next(h for h in hits if h.pattern_id == "todo")
    assert todo_hit.line_no == 2
    assert isinstance(todo_hit, BannedHit)


def test_scan_text_flags_multiple_patterns() -> None:
    text = "TODO\nFIXME\nlorem ipsum dolor sit amet\nraise NotImplementedError\n"
    hits = scan_text(text)
    rules = {h.pattern_id for h in hits}
    assert {"todo", "fixme", "lorem_ipsum"}.issubset(rules)
    assert "not_implemented_error" in rules or "not_implemented_call" in rules


def test_scan_text_case_insensitive_lorem() -> None:
    hits = scan_text("Some LOREM IPSUM here.\n")
    assert any(h.pattern_id == "lorem_ipsum" for h in hits)


def test_scan_text_placeholder_word() -> None:
    hits = scan_text("This is a Placeholder for later.\n")
    assert any(h.pattern_id == "placeholder_word" for h in hits)
