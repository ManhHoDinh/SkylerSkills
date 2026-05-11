"""Unit tests for src/secrets/envelope.py and src/logging/redactor.py (T-219)."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.logging.redactor import (  # noqa: E402
    RedactingLogger,
    clear_secrets,
    register_secret,
)
from src.secrets.envelope import (  # noqa: E402
    SecretMissingError,
    resolve_secrets,
    sanitize_for_log,
)


@pytest.fixture(autouse=True)
def reset_registry():
    clear_secrets()
    yield
    clear_secrets()


# ---------- resolve_secrets ----------


def test_resolve_required_present():
    skill = {"secrets": {"required": ["OPENAI_KEY"], "optional": []}}
    env = {"OPENAI_KEY": "sk-abc123"}
    out = resolve_secrets(skill, env)
    assert out == {"OPENAI_KEY": "sk-abc123"}


def test_resolve_required_missing_raises():
    skill = {"secrets": {"required": ["OPENAI_KEY", "GITHUB_TOKEN"], "optional": []}}
    env = {"OPENAI_KEY": "x"}
    with pytest.raises(SecretMissingError) as ei:
        resolve_secrets(skill, env)
    assert "GITHUB_TOKEN" in str(ei.value)


def test_resolve_optional_skipped_when_missing():
    skill = {"secrets": {"required": [], "optional": ["MAYBE"]}}
    out = resolve_secrets(skill, {})
    assert out == {}


def test_resolve_optional_included_when_present():
    skill = {"secrets": {"required": [], "optional": ["MAYBE"]}}
    out = resolve_secrets(skill, {"MAYBE": "hello"})
    assert out == {"MAYBE": "hello"}


def test_resolve_no_secrets_section():
    skill = {}
    out = resolve_secrets(skill, {"X": "y"})
    assert out == {}


def test_resolve_bad_shape_raises():
    skill = {"secrets": {"required": "not-a-list"}}
    with pytest.raises(ValueError):
        resolve_secrets(skill, {})


# ---------- sanitize_for_log ----------


def test_sanitize_replaces_values_with_redacted_marker():
    out = sanitize_for_log(
        "the api key is sk-abc123 ok",
        ["OPENAI_KEY"],
        ["sk-abc123"],
    )
    assert "sk-abc123" not in out
    assert "<REDACTED:OPENAI_KEY>" in out


def test_sanitize_skips_empty_values():
    out = sanitize_for_log("hello world", ["EMPTY"], [""])
    assert out == "hello world"


def test_sanitize_longer_values_first():
    out = sanitize_for_log(
        "value abcXYZ inside abc",
        ["SHORT", "LONG"],
        ["abc", "abcXYZ"],
    )
    assert "<REDACTED:LONG>" in out
    # the shorter pattern still matches the literal 'abc' that remains
    assert "<REDACTED:SHORT>" in out


def test_sanitize_length_mismatch_raises():
    with pytest.raises(ValueError):
        sanitize_for_log("x", ["A", "B"], ["1"])


# ---------- redactor ----------


def test_redacting_logger_scrubs_registered_secret(caplog):
    register_secret("OPENAI_KEY", "sk-supersecret")
    log = RedactingLogger(name="t.redactor.a")
    with caplog.at_level(logging.INFO, logger="t.redactor.a"):
        log.info("using key=%s now", "sk-supersecret")
    msgs = [r.getMessage() for r in caplog.records]
    assert any("<REDACTED:OPENAI_KEY>" in m for m in msgs)
    assert not any("sk-supersecret" in m for m in msgs)


def test_redacting_logger_handles_multiple_secrets(caplog):
    register_secret("A", "alpha-value")
    register_secret("B", "beta-value")
    log = RedactingLogger(name="t.redactor.b")
    with caplog.at_level(logging.INFO, logger="t.redactor.b"):
        log.info("got alpha-value and beta-value")
    msgs = [r.getMessage() for r in caplog.records]
    joined = "\n".join(msgs)
    assert "alpha-value" not in joined
    assert "beta-value" not in joined
    assert "<REDACTED:A>" in joined
    assert "<REDACTED:B>" in joined


def test_redacting_logger_passes_through_with_no_secrets(caplog):
    log = RedactingLogger(name="t.redactor.c")
    with caplog.at_level(logging.INFO, logger="t.redactor.c"):
        log.info("hello %s", "world")
    msgs = [r.getMessage() for r in caplog.records]
    assert msgs == ["hello world"]
