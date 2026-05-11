"""Redacting logger: wraps stdlib logger and scrubs known secret values.

Use register_secret(name, value) to add values to the redactor's pattern list.
All log messages routed through RedactingLogger have those values replaced
with '<REDACTED:NAME>' before write.
"""
from __future__ import annotations

import logging
from threading import RLock
from typing import Dict, Optional

from src.secrets.envelope import sanitize_for_log


class _SecretRegistry:
    def __init__(self) -> None:
        self._lock = RLock()
        self._secrets: Dict[str, str] = {}

    def register(self, name: str, value: str) -> None:
        if not name:
            raise ValueError("secret name required")
        if not isinstance(value, str):
            raise TypeError("secret value must be str")
        with self._lock:
            self._secrets[name] = value

    def clear(self) -> None:
        with self._lock:
            self._secrets.clear()

    def items(self):
        with self._lock:
            return list(self._secrets.items())


_REGISTRY = _SecretRegistry()


def register_secret(name: str, value: str) -> None:
    """Register a secret value to be redacted from logs."""
    _REGISTRY.register(name, value)


def clear_secrets() -> None:
    """Forget all registered secrets. Intended for tests."""
    _REGISTRY.clear()


def _redact(text: str) -> str:
    items = _REGISTRY.items()
    if not items:
        return text
    names = [n for n, _ in items]
    values = [v for _, v in items]
    return sanitize_for_log(text, names, values)


class RedactingLogger:
    """stdlib-logger wrapper that redacts registered secret values."""

    def __init__(self, logger: Optional[logging.Logger] = None, name: Optional[str] = None):
        self._logger = logger if logger is not None else logging.getLogger(name or __name__)

    def _format(self, msg: str, args) -> str:
        try:
            formatted = msg % args if args else msg
        except Exception:
            formatted = " ".join([msg, *map(repr, args)]) if args else msg
        return _redact(formatted)

    def debug(self, msg: str, *args, **kwargs) -> None:
        self._logger.debug(self._format(msg, args), **kwargs)

    def info(self, msg: str, *args, **kwargs) -> None:
        self._logger.info(self._format(msg, args), **kwargs)

    def warning(self, msg: str, *args, **kwargs) -> None:
        self._logger.warning(self._format(msg, args), **kwargs)

    def error(self, msg: str, *args, **kwargs) -> None:
        self._logger.error(self._format(msg, args), **kwargs)

    def critical(self, msg: str, *args, **kwargs) -> None:
        self._logger.critical(self._format(msg, args), **kwargs)

    def exception(self, msg: str, *args, **kwargs) -> None:
        self._logger.exception(self._format(msg, args), **kwargs)


__all__ = [
    "RedactingLogger",
    "register_secret",
    "clear_secrets",
]
