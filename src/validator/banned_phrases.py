"""Banned-phrase detector (T-412).

Scans free-form text for placeholder strings and incomplete-work markers
that must never reach merged artifacts. The detector is used by the
validator agent as a final gate before promoting a draft to `active`.

Patterns
--------
Each pattern is a case-insensitive substring or regex. The detector
returns a list of (pattern_id, span_start, span_end, line_no) tuples so
the caller can surface line-pinned errors.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Sequence


@dataclass(frozen=True)
class BannedHit:
    pattern_id: str
    pattern: str
    line_no: int
    column: int
    excerpt: str


# (pattern_id, regex pattern, case_insensitive)
DEFAULT_PATTERNS: tuple[tuple[str, str, bool], ...] = (
    ("todo", r"\bTODO\b", False),
    ("fixme", r"\bFIXME\b", False),
    ("xxx", r"\bXXX\b", False),
    ("hack", r"\bHACK\b", False),
    ("not_implemented_error", r"\bNotImplementedError\b", False),
    ("not_implemented_call", r"\braise\s+NotImplementedError\b", False),
    ("lorem_ipsum", r"\blorem\s+ipsum\b", True),
    ("placeholder_word", r"\bplaceholder\b", True),
    ("tbd_word", r"\bTBD\b", False),
    ("fill_me_in", r"\bfill\s+me\s+in\b", True),
    ("your_code_here", r"\byour\s+code\s+here\b", True),
    ("foo_bar_baz", r"\bfoo\s*[,/]?\s*bar\s*[,/]?\s*baz\b", True),
)


def _compile(patterns: Sequence[tuple[str, str, bool]]) -> list[tuple[str, re.Pattern[str]]]:
    out: list[tuple[str, re.Pattern[str]]] = []
    for pid, pat, ci in patterns:
        flags = re.IGNORECASE if ci else 0
        out.append((pid, re.compile(pat, flags)))
    return out


def scan_text(text: str, patterns: Sequence[tuple[str, str, bool]] = DEFAULT_PATTERNS) -> List[BannedHit]:
    """Return one BannedHit per pattern match. Empty list ⇒ clean."""
    compiled = _compile(patterns)
    hits: List[BannedHit] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for pid, pat in compiled:
            for m in pat.finditer(line):
                excerpt = line[max(0, m.start() - 10) : m.end() + 10]
                hits.append(
                    BannedHit(
                        pattern_id=pid,
                        pattern=pat.pattern,
                        line_no=line_no,
                        column=m.start() + 1,
                        excerpt=excerpt.strip(),
                    )
                )
    return hits


def scan_file(path: str, patterns: Sequence[tuple[str, str, bool]] = DEFAULT_PATTERNS) -> List[BannedHit]:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return scan_text(f.read(), patterns)


def scan_paths(paths: Iterable[str]) -> dict:
    """Walk a list of file paths and return {path: [hits]} for non-clean files."""
    out: dict[str, list[BannedHit]] = {}
    for p in paths:
        hits = scan_file(p)
        if hits:
            out[p] = hits
    return out
