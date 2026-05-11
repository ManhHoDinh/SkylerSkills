"""BaseAgent: shared agent runtime primitives (T-207..T-214 support).

Provides:
- prompt loading + sha256 verification
- per-role allowed_actions permission check (path/mode)
- step-start / step-end emission via state_machine.writer (best-effort)
- ed25519 signing of arbitrary payloads via src.crypto.sig
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple

from src.crypto import keys as crypto_keys
from src.crypto import sig as crypto_sig


# Allowed write surfaces per role. Validated against repo-relative path prefixes.
# Roles map 1:1 to the role enum in schema/skill.schema.json.
ROLE_ALLOWED_WRITE_PREFIXES: Dict[str, Tuple[str, ...]] = {
    "planner": ("tasks/", "logs/"),
    "reviewer": ("reviews/", "logs/"),
    "executor": ("artifacts/", "tasks/", "state/", "logs/", "orchestration/claims/"),
    "validator": ("logs/", "reviews/"),
    "archivist": ("tasks/done/", "logs/", "orchestration/pipeline/"),
    "memory_writer": ("memory/", "logs/"),
    "catalog_builder": ("catalog/", "ops/", "logs/"),
    "orchestrator": (
        "tasks/",
        "orchestration/",
        "state/",
        "logs/",
        "memory/",
    ),
}

# All roles may read everywhere; we only restrict writes.
READ_ALWAYS_ALLOWED = True


class PromptHashMismatch(Exception):
    """Loaded prompt content's sha256 disagrees with the declared hash."""


class PermissionDenied(Exception):
    """Agent attempted a path/mode outside its role's allowed_actions."""


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _canonical_json(d: Dict[str, Any]) -> bytes:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class BaseAgent:
    """Base class for all agent runtimes."""

    role: str = "executor"  # overridden by subclasses

    def __init__(
        self,
        agent_id: str,
        role: Optional[str] = None,
        model_version: str = "claude-opus-4-7",
        **kwargs: Any,
    ) -> None:
        self.agent_id = agent_id
        if role is not None:
            self.role = role
        self.model_version = model_version
        # Tolerate extra constructor kwargs from subclasses.
        for k, v in kwargs.items():
            if not hasattr(self, k):
                setattr(self, k, v)

    @property
    def full_agent_id(self) -> str:
        """Canonical 'agent:<role>.<name>' identifier used in events / signatures."""
        return f"agent:{self.role}.{self.agent_id}"

    # ---------- prompts ----------

    @staticmethod
    def load_prompt(prompt_ref: str, repo_root: Optional[Path] = None) -> str:
        """Read a prompt file. prompt_ref is a repo-relative path or absolute."""
        p = Path(prompt_ref)
        if not p.is_absolute() and repo_root is not None:
            p = Path(repo_root) / p
        return p.read_text("utf-8")

    @staticmethod
    def verify_prompt_hash(prompt_text: str, declared_hash: str) -> bool:
        """declared_hash is 'sha256:<64hex>'; recompute and compare."""
        if not declared_hash.startswith("sha256:"):
            raise PromptHashMismatch(f"declared_hash missing sha256: prefix: {declared_hash[:16]}")
        want = declared_hash[len("sha256:") :].lower()
        got = _sha256_hex(prompt_text.encode("utf-8"))
        return got == want

    # ---------- permissions ----------

    def check_permissions(self, path: str, mode: str) -> bool:
        """Return True iff this agent's role may perform mode on path.

        mode: 'read' | 'write'.
        Reads are always allowed.  Writes must fall under a prefix declared
        for this role in ROLE_ALLOWED_WRITE_PREFIXES.
        """
        if mode == "read":
            return READ_ALWAYS_ALLOWED
        if mode != "write":
            return False
        rel = path
        try:
            rel = str(Path(path).as_posix())
        except Exception:
            rel = path
        rel = rel.rstrip("/")
        prefixes = ROLE_ALLOWED_WRITE_PREFIXES.get(self.role, ())
        for pref in prefixes:
            p = pref.rstrip("/")
            if rel == p or rel.startswith(p + "/"):
                return True
        return False

    def require_permission(self, path: str, mode: str) -> None:
        if not self.check_permissions(path, mode):
            raise PermissionDenied(
                f"role={self.role} agent={self.agent_id} cannot {mode} {path}"
            )

    # ---------- state machine emission ----------

    def emit_step_start(
        self,
        task_id: str,
        step_id: str,
        from_state: str = "APPROVED",
        to_state: str = "EXECUTING",
        on: str = "executor_claimed",
        evidence: Optional[Dict[str, Any]] = None,
        notes: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        return self._emit_transition(
            task_id=task_id,
            from_state=from_state,
            to_state=to_state,
            on=on,
            evidence={"step_id": step_id, **(evidence or {})},
            notes=notes,
        )

    def emit_step_end(
        self,
        task_id: str,
        step_id: str,
        from_state: str = "EXECUTING",
        to_state: str = "VALIDATING",
        on: str = "execution_complete",
        evidence: Optional[Dict[str, Any]] = None,
        notes: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        return self._emit_transition(
            task_id=task_id,
            from_state=from_state,
            to_state=to_state,
            on=on,
            evidence={"step_id": step_id, **(evidence or {})},
            notes=notes,
        )

    def _emit_transition(
        self,
        task_id: str,
        from_state: str,
        to_state: str,
        on: str,
        evidence: Optional[Dict[str, Any]],
        notes: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        try:
            from src.state_machine import writer as sm_writer  # lazy import
        except ImportError:
            return None
        actor = f"agent:{self.role}.{self.agent_id}"
        try:
            return sm_writer.append_transition(
                task_id=task_id,
                from_state=from_state,
                to_state=to_state,
                on=on,
                actor=actor,
                evidence=evidence or {},
                notes=notes,
                signing_agent_id=self.agent_id,
            )
        except Exception:
            return None

    # ---------- signing ----------

    def sign(self, payload: Dict[str, Any]) -> str:
        """Return 'ed25519:<b64>' signature over canonical JSON of payload."""
        priv, _pub = crypto_keys.load_keypair(self.agent_id)
        raw = crypto_sig.sign(_canonical_json(payload), priv)
        return crypto_sig.encode_sig(raw)


__all__ = [
    "BaseAgent",
    "PermissionDenied",
    "PromptHashMismatch",
    "ROLE_ALLOWED_WRITE_PREFIXES",
]
