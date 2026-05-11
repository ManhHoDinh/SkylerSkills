"""Secrets envelope (T-219).

Skills declare required and optional secret names. Resolution looks up values
from the environment at runtime; values are never persisted to disk or logged.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional


class SecretMissingError(Exception):
    """Raised when a required secret is not present in the env provider."""


def _extract_names(skill: Mapping[str, Any], key: str) -> List[str]:
    sec = skill.get("secrets") if isinstance(skill, Mapping) else None
    if not sec:
        return []
    names = sec.get(key) or []
    if not isinstance(names, list):
        raise ValueError(f"skill.secrets.{key} must be a list, got {type(names).__name__}")
    out: List[str] = []
    for n in names:
        if not isinstance(n, str) or not n:
            raise ValueError(f"skill.secrets.{key} contains non-string: {n!r}")
        out.append(n)
    return out


def resolve_secrets(
    skill: Mapping[str, Any],
    env_provider: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    """Return dict of secret-name -> value.

    Required names must be present (else SecretMissingError); optional names
    are included if present and skipped otherwise.

    Values are NOT persisted, NOT logged. Callers receive the dict directly.
    """
    env = env_provider if env_provider is not None else os.environ
    required = _extract_names(skill, "required")
    optional = _extract_names(skill, "optional")

    out: Dict[str, str] = {}
    missing: List[str] = []
    for name in required:
        if name in env:
            out[name] = env[name]
        else:
            missing.append(name)
    if missing:
        raise SecretMissingError(
            f"missing required secrets: {', '.join(missing)}"
        )
    for name in optional:
        if name in env:
            out[name] = env[name]
    return out


def sanitize_for_log(
    text: str,
    secret_names: Iterable[str],
    secret_values: Iterable[str],
) -> str:
    """Replace every occurrence of a secret value with '<REDACTED:NAME>'.

    Empty / whitespace-only values are skipped to avoid catastrophic replacement.
    Longer values are replaced first so substrings of one secret in another
    do not leak through.
    """
    names = list(secret_names)
    values = list(secret_values)
    if len(names) != len(values):
        raise ValueError("secret_names and secret_values must be the same length")
    pairs = [
        (n, v) for n, v in zip(names, values) if v and v.strip()
    ]
    pairs.sort(key=lambda nv: len(nv[1]), reverse=True)
    out = text
    for name, value in pairs:
        out = out.replace(value, f"<REDACTED:{name}>")
    return out


__all__ = [
    "SecretMissingError",
    "resolve_secrets",
    "sanitize_for_log",
]
