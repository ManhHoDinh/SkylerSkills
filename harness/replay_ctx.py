"""Deterministic context for the e2e harness + replay-bench (T-301/T-302).

Pins every documented source of non-determinism so byte-identical runs are
possible:

  * ``_utc_now_iso``  in src.* modules → monotonic counter from a fixed epoch
  * ``_now_iso``      in src.locks.fs_lock → same
  * ``secrets.token_hex`` globally → SHA-256(seed‖counter) prefix

The signatures themselves stay reproducible: identical canonical-JSON inputs
fed to ed25519 with the same private key always produce identical 64-byte
outputs.  Therefore, with this context active AND the same ops/keys/ keys
re-used, the produced artifact tree is byte-identical across runs.

Usage::

    with deterministic_context(seed=42, base_time="2026-05-11T00:00:00.000000Z"):
        run_pipeline(...)
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import importlib
import secrets as _secrets
from contextlib import contextmanager
from itertools import count as _count
from typing import Iterator, List, Tuple


_MODULES_WITH_UTC_NOW_ISO: tuple[str, ...] = (
    "src.state_machine.writer",
    "src.pipeline.transport",
    "src.agents.executor",
    "src.agents.archivist",
    "src.agents.catalog_builder",
    "src.agents.planner",
    "src.agents.reviewer",
    "src.agents.validator",
    "src.agents.memory_writer",
    "src.memory.marker",
)


def _parse_iso(s: str) -> _dt.datetime:
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return _dt.datetime.fromisoformat(s)


@contextmanager
def deterministic_context(
    seed: int = 42,
    base_time: str = "2026-05-11T00:00:00.000000Z",
) -> Iterator[None]:
    """Patch clocks + secrets.token_hex for byte-identical reruns."""
    epoch = _parse_iso(base_time)
    if epoch.tzinfo is None:
        epoch = epoch.replace(tzinfo=_dt.timezone.utc)

    tick = _count(0)

    def fake_now_iso() -> str:
        i = next(tick)
        t = epoch + _dt.timedelta(microseconds=i)
        return t.isoformat(timespec="microseconds").replace("+00:00", "Z")

    token_tick = _count(0)
    seed_bytes = str(seed).encode("utf-8")

    def fake_token_hex(nbytes: int = 32) -> str:
        i = next(token_tick)
        h = hashlib.sha256(seed_bytes + b":" + str(i).encode("ascii")).hexdigest()
        return h[: nbytes * 2]

    patches: List[Tuple[object, str, object]] = []

    for name in _MODULES_WITH_UTC_NOW_ISO:
        try:
            mod = importlib.import_module(name)
        except ImportError:
            continue
        if hasattr(mod, "_utc_now_iso"):
            patches.append((mod, "_utc_now_iso", getattr(mod, "_utc_now_iso")))
            setattr(mod, "_utc_now_iso", fake_now_iso)

    try:
        fs_lock = importlib.import_module("src.locks.fs_lock")
    except ImportError:
        fs_lock = None
    if fs_lock is not None and hasattr(fs_lock, "_now_iso"):
        patches.append((fs_lock, "_now_iso", fs_lock._now_iso))
        fs_lock._now_iso = fake_now_iso

    # Patch module-level `secrets` bindings to a fake namespace that overrides
    # token_hex but inherits everything else.  Patching the stdlib module
    # in-place would leak to unrelated code, so we replace only the module-
    # local reference where each call site looks it up.
    class _FakeSecrets:
        def __init__(self, original):
            self._original = original
            self.token_hex = fake_token_hex

        def __getattr__(self, item):  # pragma: no cover - delegate fall-through
            return getattr(self._original, item)

    for name in (
        "src.locks.fs_lock",
        "src.pipeline.transport",
        "src.agents.memory_writer",
        "src.agents.catalog_builder",
    ):
        try:
            mod = importlib.import_module(name)
        except ImportError:
            continue
        if hasattr(mod, "secrets"):
            patches.append((mod, "secrets", mod.secrets))
            mod.secrets = _FakeSecrets(mod.secrets)  # type: ignore[attr-defined]

    try:
        yield
    finally:
        for obj, attr, original in reversed(patches):
            setattr(obj, attr, original)


__all__ = ["deterministic_context"]
