"""Signed request.yaml submission validator (T-314).

Pipeline:
  1. load_request(path)         -> dict (YAML parse)
  2. validate_request(req)      -> schema/request.schema.json
  3. verify_request_signature() -> ed25519 sig vs submitted_by agent pubkey
  4. submit_request(path)       -> staged copy into tasks/inbox/<request_id>.yaml

Sign canonicalised JSON of (request minus 'signature' field) with ed25519.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

import jsonschema
import yaml

from src.crypto.keys import load_keypair, load_public_key
from src.crypto.sig import decode_sig, encode_sig, sign, verify

REQUEST_SCHEMA_PATH = Path("schema/request.schema.json")
DEFAULT_INBOX_DIR = Path("tasks/inbox")

_SIG_EXCLUDE = {"signature"}


class InboxAuthError(Exception):
    """Generic inbox authentication failure."""


class SignatureInvalid(InboxAuthError):
    """ed25519 signature verification failed or missing."""


class SchemaInvalid(InboxAuthError):
    """request.yaml does not validate against schema/request.schema.json."""


def _coerce_iso(value: Any) -> Any:
    """YAML parses ISO timestamps to datetime; the schema wants strings."""
    import datetime as _dt

    if isinstance(value, _dt.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=_dt.timezone.utc)
        return value.isoformat(timespec="microseconds").replace("+00:00", "Z")
    if isinstance(value, _dt.date):
        return value.isoformat()
    return value


def _normalize(req: Dict[str, Any]) -> Dict[str, Any]:
    """Stringify datetime values that the schema declares as strings."""
    for k in ("submitted_at", "deadline"):
        if k in req:
            req[k] = _coerce_iso(req[k])
    return req


def _canonical_json(d: Dict[str, Any]) -> bytes:
    return json.dumps(
        d, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str,
    ).encode("utf-8")


def _strip(d: Dict[str, Any], exclude: set) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if k not in exclude}


def _agent_id_from_submitted_by(submitted_by: str) -> str:
    """'agent:role.name' -> 'role.name'. Raise for 'user:' submissions."""
    if not submitted_by.startswith("agent:"):
        raise SignatureInvalid(
            f"only agent-signed submissions can be cryptographically verified: {submitted_by}"
        )
    return submitted_by[len("agent:") :]


def load_request(path: Path) -> Dict[str, Any]:
    """Parse a request.yaml file. Returns dict; raises SchemaInvalid on parse failure."""
    raw = Path(path).read_text("utf-8")
    body = yaml.safe_load(raw)
    if not isinstance(body, dict):
        raise SchemaInvalid(f"request.yaml did not parse to a dict: {path}")
    return _normalize(body)


def validate_request(req: Dict[str, Any], schema_path: Optional[Path] = None) -> None:
    """Validate against schema/request.schema.json. Raises SchemaInvalid on failure."""
    sp = schema_path or REQUEST_SCHEMA_PATH
    try:
        schema = json.loads(Path(sp).read_text("utf-8"))
    except FileNotFoundError as e:
        raise SchemaInvalid(f"schema not found: {sp}") from e
    try:
        jsonschema.validate(req, schema)
    except jsonschema.ValidationError as e:
        raise SchemaInvalid(str(e)[:500]) from e


def sign_request(req: Dict[str, Any], signing_agent_id: str) -> Dict[str, Any]:
    """Compute ed25519 signature over canonical JSON of (req minus signature).

    Sets req['signature'] = 'ed25519:<b64>' and returns the mutated dict.
    """
    priv, _pub = load_keypair(signing_agent_id)
    payload = _canonical_json(_strip(req, _SIG_EXCLUDE))
    raw = sign(payload, priv)
    req["signature"] = encode_sig(raw)
    return req


def verify_request_signature(req: Dict[str, Any]) -> bool:
    """Verify ed25519 sig matches submitted_by agent's public key.

    Raises SignatureInvalid on any failure. Returns True on success.
    """
    sig_field = req.get("signature")
    if not sig_field:
        raise SignatureInvalid("request missing 'signature' field")
    submitted_by = req.get("submitted_by", "")
    agent_id = _agent_id_from_submitted_by(submitted_by)
    try:
        pub = load_public_key(agent_id)
    except FileNotFoundError as e:
        raise SignatureInvalid(f"public key not found for {agent_id}") from e
    try:
        raw_sig = decode_sig(sig_field)
    except ValueError as e:
        raise SignatureInvalid(str(e)) from e
    payload = _canonical_json(_strip(req, _SIG_EXCLUDE))
    if not verify(payload, raw_sig, pub):
        raise SignatureInvalid(
            f"ed25519 verification failed for {submitted_by}"
        )
    return True


def submit_request(
    req_yaml_path: Path,
    inbox_dir: Optional[Path] = None,
    schema_path: Optional[Path] = None,
) -> Path:
    """Load + validate + verify-sig + atomically stage into the inbox.

    Returns the final inbox path: tasks/inbox/<request_id>.yaml.
    """
    body = load_request(req_yaml_path)
    validate_request(body, schema_path)
    verify_request_signature(body)
    dest_dir = Path(inbox_dir) if inbox_dir is not None else DEFAULT_INBOX_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{body['request_id']}.yaml"
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_text(yaml.safe_dump(body, sort_keys=True), encoding="utf-8")
    os.replace(str(tmp), str(dest))
    return dest


__all__ = [
    "DEFAULT_INBOX_DIR",
    "InboxAuthError",
    "REQUEST_SCHEMA_PATH",
    "SchemaInvalid",
    "SignatureInvalid",
    "load_request",
    "sign_request",
    "submit_request",
    "validate_request",
    "verify_request_signature",
]
