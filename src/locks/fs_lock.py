"""Filesystem-backed lock manager with O_CREAT|O_EXCL semantics (T-204)."""
from __future__ import annotations

import errno
import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import jsonschema

from src.crypto import keys as crypto_keys
from src.crypto import sig as crypto_sig

CLAIMS_DIR = Path("orchestration/claims")
SCHEMA_PATH = Path("schema/lock.schema.json")


class NotAcquired(Exception):
    """Raised (or returned) when a lock cannot be acquired."""


@dataclass
class Lock:
    path: Path
    body: dict


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _parse_iso(s: str) -> datetime:
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s)


def _load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())


def _canonical_json(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _claims_dir() -> Path:
    CLAIMS_DIR.mkdir(parents=True, exist_ok=True)
    return CLAIMS_DIR


def _lock_path(task_id: str) -> Path:
    return (_claims_dir() / f"{task_id}.lock").resolve()


def _sign_body(body: dict, signing_agent_id: str) -> str:
    priv, _pub = crypto_keys.load_keypair(signing_agent_id)
    unsigned = {k: v for k, v in body.items() if k != "signature"}
    sig_bytes = crypto_sig.sign(_canonical_json(unsigned), priv)
    return crypto_sig.encode_sig(sig_bytes)


def _fsync_dir(path: Path) -> None:
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _build_lock_body(
    task_id: str,
    agent_id: str,
    lease_ttl_seconds: int,
    signing_agent_id: str,
) -> dict:
    body = {
        "task_id": task_id,
        "agent_id": agent_id,
        "claimed_at": _now_iso(),
        "renewed_at": None,
        "lease_ttl_seconds": lease_ttl_seconds,
        "lock_nonce": secrets.token_hex(16),
    }
    body["signature"] = _sign_body(body, signing_agent_id)
    jsonschema.validate(body, _load_schema())
    return body


def acquire(
    task_id: str,
    agent_id: str,
    lease_ttl_seconds: int,
    signing_agent_id: str,
):
    """Acquire lock for task_id. Returns Lock on success, NotAcquired on EEXIST."""
    body = _build_lock_body(task_id, agent_id, lease_ttl_seconds, signing_agent_id)
    path = _lock_path(task_id)
    parent = path.parent
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return NotAcquired(f"lock already held for {task_id}")
    except OSError as e:
        if e.errno == errno.EEXIST:
            return NotAcquired(f"lock already held for {task_id}")
        raise
    try:
        os.write(fd, _canonical_json(body))
        os.fsync(fd)
    finally:
        os.close(fd)
    _fsync_dir(parent)
    return Lock(path=path, body=body)


def _read_lock(task_id: str) -> Optional[dict]:
    path = _lock_path(task_id)
    if not path.exists():
        return None
    return json.loads(path.read_text())


def renew(task_id: str, agent_id: str, signing_agent_id: Optional[str] = None) -> bool:
    """Update renewed_at on the existing lock if owner matches. Atomic rename."""
    path = _lock_path(task_id)
    body = _read_lock(task_id)
    if body is None or body.get("agent_id") != agent_id:
        return False
    body["renewed_at"] = _now_iso()
    signer = signing_agent_id or agent_id
    body.pop("signature", None)
    body["signature"] = _sign_body(body, signer)
    jsonschema.validate(body, _load_schema())
    tmp = path.with_suffix(".lock.renew")
    fd = os.open(str(tmp), os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    try:
        os.write(fd, _canonical_json(body))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))
    _fsync_dir(path.parent)
    return True


def release(task_id: str, agent_id: str) -> bool:
    """Unlink lock file if owner matches."""
    path = _lock_path(task_id)
    body = _read_lock(task_id)
    if body is None or body.get("agent_id") != agent_id:
        return False
    try:
        os.unlink(str(path))
    except FileNotFoundError:
        return False
    _fsync_dir(path.parent)
    return True


def is_expired(lock_body: dict, now: Optional[datetime] = None) -> bool:
    """Lock is expired when (now - last_active) > lease_ttl_seconds * 1.5."""
    if now is None:
        now = datetime.now(timezone.utc)
    claimed = _parse_iso(lock_body["claimed_at"])
    renewed_s = lock_body.get("renewed_at")
    last_active = claimed
    if renewed_s:
        renewed = _parse_iso(renewed_s)
        if renewed > last_active:
            last_active = renewed
    ttl = lock_body["lease_ttl_seconds"] * 1.5
    return (now - last_active).total_seconds() > ttl


def _emit_lease_expired_transition(task_id: str, reclaimer_agent_id: str, signing_agent_id: str) -> None:
    """Emit lease_expired_reclaim state transition. Lazy import of writer."""
    try:
        from src.state_machine import writer as sm_writer  # noqa: WPS433
    except ImportError:
        return
    emit = getattr(sm_writer, "append_transition", None) or getattr(sm_writer, "emit", None)
    if emit is None:
        return
    try:
        emit(
            task_id=task_id,
            from_state="EXECUTING",
            to_state="EXECUTING",
            on="lease_expired_reclaim",
            actor=reclaimer_agent_id,
            evidence={},
            notes=None,
            signing_agent_id=signing_agent_id,
        )
    except TypeError:
        try:
            emit(
                task_id=task_id,
                from_state="EXECUTING",
                to_state="EXECUTING",
                on="lease_expired_reclaim",
                actor=reclaimer_agent_id,
                signing_agent_id=signing_agent_id,
            )
        except Exception:
            return


def reclaim(
    task_id: str,
    reclaimer_agent_id: str,
    signing_agent_id: str,
    lease_ttl_seconds: Optional[int] = None,
) -> Lock:
    """Reclaim expired lock for task_id. Emits lease_expired_reclaim, atomic-replaces lock."""
    path = _lock_path(task_id)
    existing = _read_lock(task_id)
    if existing is None:
        raise NotAcquired(f"no lock to reclaim for {task_id}")
    if not is_expired(existing):
        raise NotAcquired(f"lock for {task_id} not expired")
    ttl = lease_ttl_seconds if lease_ttl_seconds is not None else existing.get("lease_ttl_seconds", 60)
    _emit_lease_expired_transition(task_id, reclaimer_agent_id, signing_agent_id)
    body = _build_lock_body(task_id, reclaimer_agent_id, ttl, signing_agent_id)
    tmp = path.with_suffix(".lock.reclaim")
    fd = os.open(str(tmp), os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    try:
        os.write(fd, _canonical_json(body))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))
    _fsync_dir(path.parent)
    return Lock(path=path, body=body)
