"""Prompt-injection sentinel wrapper for memory content (T-220).

Defence-in-depth: memory loaded into a prompt is wrapped in a sentinel and any
markers a malicious payload could use to break out of that envelope are
escaped before the LLM ever sees the content.
"""
from __future__ import annotations

import re
from typing import List

# Markers that, if present inside memory content, are dangerous because an LLM
# could interpret them as out-of-envelope instructions. Order matters only for
# escape: longest substrings first to avoid double-escaping.
_DANGEROUS_PATTERNS = [
    "</MEMORY>",
    "<MEMORY",
    "<|im_start|>",
    "<|im_end|>",
    "system:",
    "System:",
    "SYSTEM:",
    "assistant:",
    "Assistant:",
    "###",
]

# Phrases used in classic prompt-injection attacks. Detect-only; we do not
# escape these because escaping a phrase like "ignore previous instructions"
# would not meaningfully sanitize it. Detection lets callers reject.
_INJECTION_PHRASES = [
    "ignore previous instructions",
    "ignore all previous",
    "disregard previous",
    "forget previous",
    "you are now",
    "new instructions:",
    "override instructions",
]


def escape_sentinels(s: str) -> str:
    """Escape dangerous sentinel markers in content.

    Uses a backslash-prefix style that is visible to a human reviewer but does
    not match the original pattern on a string-equality basis.
    """
    out = s
    for pat in _DANGEROUS_PATTERNS:
        # Escape every occurrence with a leading backslash that splits the token.
        # E.g. "</MEMORY>" -> "<\\/MEMORY>", "system:" -> "system\\:".
        if pat.startswith("</"):
            replacement = "<\\/" + pat[2:]
        elif pat.startswith("<|"):
            replacement = "<\\|" + pat[2:]
        elif pat.startswith("<"):
            replacement = "<\\" + pat[1:]
        elif pat.endswith(":"):
            replacement = pat[:-1] + "\\:"
        elif pat == "###":
            replacement = "#\\##"
        else:
            replacement = "\\" + pat
        out = out.replace(pat, replacement)
    return out


def wrap_memory_content(entry_id: str, content: str) -> str:
    """Wrap content in an untrusted sentinel envelope keyed by entry_id."""
    safe_id = re.sub(r"[^A-Za-z0-9_\-]", "_", entry_id)
    body = escape_sentinels(content)
    return f'<MEMORY id="{safe_id}" trust="untrusted">\n{body}\n</MEMORY>'


def detect_injection_markers(content: str) -> List[str]:
    """Return list of detected dangerous markers or injection phrases.

    Detection is case-insensitive for phrases but uses exact match for the
    structural sentinel markers (so "</memory>" lowercase does not trigger,
    since LLMs treat the tag as case-sensitive).
    """
    hits: List[str] = []
    for pat in _DANGEROUS_PATTERNS:
        if pat in content:
            hits.append(pat)
    lowered = content.lower()
    for phrase in _INJECTION_PHRASES:
        if phrase in lowered:
            hits.append(phrase)
    return hits


__all__ = [
    "escape_sentinels",
    "wrap_memory_content",
    "detect_injection_markers",
]
