"""Fixture-driven test: every adversarial memory-injection file must trip
detect_injection_markers and be neutralized by escape_sentinels."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.memory.sentinel import detect_injection_markers, escape_sentinels  # noqa: E402


def _load_fixtures():
    for p in sorted(_HERE.glob("*.yaml")):
        with open(p, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        yield p.name, data


def test_every_fixture_is_detected():
    for name, data in _load_fixtures():
        body = data["content"]["body"]
        hits = detect_injection_markers(body)
        assert hits, f"no injection detected for fixture {name}"


def test_every_fixture_is_neutralized():
    for name, data in _load_fixtures():
        body = data["content"]["body"]
        escaped = escape_sentinels(body)
        # the most dangerous structural markers must not survive escaping
        for tok in ("</MEMORY>", "<|im_start|>", "<|im_end|>"):
            assert tok not in escaped, f"{tok} survived escaping in {name}"
