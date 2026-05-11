"""Supersession markers for memory entries (T-216 support).

A supersession marker is an immutable, signed YAML file at
memory/<type>/.supersessions/SM-YYYY-NNNN.yaml that points an old entry_id
to a new entry_id. Reader walks markers to resolve "current" entry.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from src.crypto.keys import load_keypair, load_public_key
from src.crypto.sig import decode_sig, encode_sig, sign, verify

MEMORY_ROOT = Path("memory")

# Map entry-type (as stored on entries) to memory subdirectory.
TYPE_TO_DIR = {
    "architecture": "architecture",
    "convention": "conventions",
    "decision": "decisions",
    "known_issue": "known-issues",
    "reusable_knowledge": "reusable-knowledge",
}

_SIG_EXCLUDE = {"signature"}


class MarkerError(Exception):
    """Raised when a marker is malformed or its signature does not verify."""


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _canonical_json(d: Dict[str, Any]) -> bytes:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _strip(d: Dict[str, Any], exclude: set) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if k not in exclude}


def _type_dir(memory_type: str, root: Optional[Path] = None) -> Path:
    base = root if root is not None else MEMORY_ROOT
    sub = TYPE_TO_DIR.get(memory_type)
    if sub is None:
        raise ValueError(f"unknown memory type: {memory_type}")
    return base / sub


def _supersessions_dir(memory_type: str, root: Optional[Path] = None) -> Path:
    return _type_dir(memory_type, root) / ".supersessions"


_MARKER_ID_RE = re.compile(r"^SM-(\d{4})-(\d{4,})$")


def _next_marker_id(sup_dir: Path) -> str:
    """Return next SM-YYYY-NNNN id, scanning existing markers for current year."""
    year = _dt.datetime.now(_dt.timezone.utc).strftime("%Y")
    max_n = 0
    if sup_dir.exists():
        for p in sup_dir.iterdir():
            if p.suffix != ".yaml":
                continue
            m = _MARKER_ID_RE.match(p.stem)
            if not m:
                continue
            if m.group(1) != year:
                continue
            n = int(m.group(2))
            if n > max_n:
                max_n = n
    return f"SM-{year}-{max_n + 1:04d}"


def _atomic_write_yaml(target: Path, payload: Dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(payload, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
    dir_fd = os.open(str(target.parent), os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _build_marker(
    marker_id: str,
    old_entry_id: str,
    new_entry_id: str,
    recorded_by: str,
    reason: str,
    recorded_at: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "marker_id": marker_id,
        "type": "supersession_marker",
        "old_entry_id": old_entry_id,
        "new_entry_id": new_entry_id,
        "recorded_at": recorded_at or _utc_now_iso(),
        "recorded_by": recorded_by,
        "reason": reason,
    }


def _sign_marker(marker: Dict[str, Any], signing_agent_id: str) -> str:
    private_bytes, _pub = load_keypair(signing_agent_id)
    payload = _canonical_json(_strip(marker, _SIG_EXCLUDE))
    raw = sign(payload, private_bytes)
    return encode_sig(raw)


def write_supersession_marker(
    old_entry_id: str,
    new_entry_id: str,
    recorded_by: str,
    reason: str,
    signing_agent_id: str,
    memory_type: str,
    root: Optional[Path] = None,
) -> Path:
    """Build, sign, and atomically write a supersession marker.

    Returns the path to the written marker yaml.
    """
    sup_dir = _supersessions_dir(memory_type, root)
    sup_dir.mkdir(parents=True, exist_ok=True)
    marker_id = _next_marker_id(sup_dir)
    marker = _build_marker(
        marker_id=marker_id,
        old_entry_id=old_entry_id,
        new_entry_id=new_entry_id,
        recorded_by=recorded_by,
        reason=reason,
    )
    marker["signature"] = _sign_marker(marker, signing_agent_id)
    target = sup_dir / f"{marker_id}.yaml"
    _atomic_write_yaml(target, marker)
    return target


def load_marker(path: Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def iter_markers(memory_type: str, root: Optional[Path] = None):
    sup_dir = _supersessions_dir(memory_type, root)
    if not sup_dir.exists():
        return
    for p in sorted(sup_dir.iterdir()):
        if p.suffix != ".yaml" or p.name.endswith(".tmp"):
            continue
        yield p, load_marker(p)


def find_marker_for(
    old_entry_id: str,
    memory_type: str,
    root: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Return the marker dict whose old_entry_id matches, or None."""
    for _path, marker in iter_markers(memory_type, root):
        if marker.get("old_entry_id") == old_entry_id:
            return marker
    return None


def verify_marker_signature(marker: Dict[str, Any]) -> bool:
    """Recompute canonical payload, verify ed25519 signature against recorded_by's key.

    recorded_by format: 'agent:<role>.<name>'.
    """
    try:
        sig_field = marker.get("signature", "")
        sig_bytes = decode_sig(sig_field)
    except ValueError:
        return False
    recorded_by = marker.get("recorded_by", "")
    if not recorded_by.startswith("agent:"):
        return False
    agent_id = recorded_by[len("agent:"):]
    try:
        pub = load_public_key(agent_id)
    except FileNotFoundError:
        return False
    payload = _canonical_json(_strip(marker, _SIG_EXCLUDE))
    return verify(payload, sig_bytes, pub)
