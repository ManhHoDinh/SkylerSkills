"""Append-only state-transition JSONL writer with hash chain + signatures (T-202)."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from src.crypto.keys import load_keypair
from src.crypto.sig import encode_sig, sign


# Fields excluded from canonical_json input when computing entry_hash / signature.
_HASH_EXCLUDE = {"entry_hash", "signature"}
_SIG_EXCLUDE = {"signature"}

# Genesis prev_hash per N-12: 64 zeros, NO sha256: prefix.
GENESIS_PREV_HASH = "0" * 64


def canonical_json(entry: Dict[str, Any]) -> bytes:
    """RFC 8785-ish canonical JSON: sorted keys, no whitespace, UTF-8."""
    return json.dumps(
        entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _strip(entry: Dict[str, Any], exclude: set) -> Dict[str, Any]:
    return {k: v for k, v in entry.items() if k not in exclude}


def compute_entry_hash(entry: Dict[str, Any]) -> str:
    """sha256 over canonical_json(entry minus entry_hash and signature)."""
    payload = canonical_json(_strip(entry, _HASH_EXCLUDE))
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _read_last_line(path: Path) -> Optional[str]:
    if not path.exists() or path.stat().st_size == 0:
        return None
    last = None
    with path.open("rb") as f:
        for raw in f:
            line = raw.decode("utf-8").rstrip("\n")
            if line:
                last = line
    return last


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _validate_schema(entry: Dict[str, Any]) -> None:
    """Best-effort schema validation; silent skip if jsonschema unavailable."""
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return
    schema_path = Path("schema/state-transition.schema.json")
    if not schema_path.exists():
        return
    schema = json.loads(schema_path.read_text("utf-8"))
    jsonschema.validate(entry, schema)


def append_transition(
    task_id: str,
    from_state: Optional[str],
    to_state: str,
    on: str,
    actor: str,
    evidence: Optional[Dict[str, Any]],
    notes: Optional[str],
    signing_agent_id: str,
    log_path: str = "state/tasks.state.jsonl",
) -> Dict[str, Any]:
    """Append one signed, chained transition entry. Returns the entry dict."""
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    last_line = _read_last_line(path)
    if last_line is None:
        prev_hash = GENESIS_PREV_HASH
    else:
        last = json.loads(last_line)
        prev_hash = last["entry_hash"]

    entry: Dict[str, Any] = {
        "task_id": task_id,
        "from": from_state,
        "to": to_state,
        "on": on,
        "at": _utc_now_iso(),
        "actor": actor,
        "evidence": evidence if evidence is not None else {},
        "notes": notes,
        "prev_hash": prev_hash,
    }

    entry["entry_hash"] = compute_entry_hash(entry)

    private_bytes, _public_bytes = load_keypair(signing_agent_id)
    sig_payload = canonical_json(_strip(entry, _SIG_EXCLUDE))
    raw_sig = sign(sig_payload, private_bytes)
    entry["signature"] = encode_sig(raw_sig)

    _validate_schema(entry)

    line = json.dumps(entry, sort_keys=False, ensure_ascii=False) + "\n"
    data = line.encode("utf-8")

    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, data)
        try:
            os.fdatasync(fd)
        except (AttributeError, OSError):
            os.fsync(fd)
    finally:
        os.close(fd)

    return entry
