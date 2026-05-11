"""Memory writer (T-212): signed, append-only writes via .staging + atomic rename.

Critical invariant: NO in-place edits of memory/<type>/*.yaml.
All writes go through memory/.staging/ and complete via atomic os.replace into
their final path. Supersession is a two-file batch (new entry + marker) committed
via a batch manifest under memory/.staging/.done/.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import secrets as _secrets
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from src.crypto.keys import load_keypair
from src.crypto.sig import encode_sig, sign
from src.memory.marker import (
    MEMORY_ROOT,
    TYPE_TO_DIR,
    _build_marker,
    _next_marker_id,
    _sign_marker,
    _supersessions_dir,
    _type_dir,
)

INDEX_PATH = MEMORY_ROOT / "index.yaml"

_TYPE_TO_PREFIX = {
    "decision": "ADR",
    "known_issue": "KI",
    "reusable_knowledge": "RK",
    "convention": "CONV",
    "architecture": "ARCH",
}

_PREFIX_TO_TYPE = {v: k for k, v in _TYPE_TO_PREFIX.items()}

_ENTRY_ID_RE = re.compile(r"^(ADR|KI|RK|CONV|ARCH)-\d{3,}$")
_SIG_EXCLUDE = {"signature"}


class MemoryWriterError(Exception):
    """Generic memory writer error."""


class PermissionError_(MemoryWriterError):
    """Raised when a caller lacks the role required for the operation."""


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


def _staging_dir(root: Optional[Path] = None) -> Path:
    base = root if root is not None else MEMORY_ROOT
    d = base / ".staging"
    d.mkdir(parents=True, exist_ok=True)
    (d / ".done").mkdir(parents=True, exist_ok=True)
    return d


def _staging_write_yaml(staging_path: Path, payload: Dict[str, Any]) -> None:
    """Write to <staging_path>.tmp, fsync, then atomic-rename to <staging_path>."""
    tmp = staging_path.with_suffix(staging_path.suffix + ".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(payload, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, staging_path)
    dir_fd = os.open(str(staging_path.parent), os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _commit_rename(src: Path, dst: Path) -> None:
    """Atomically move src into dst (dst's parent must exist)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)
    dir_fd = os.open(str(dst.parent), os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _next_entry_id(memory_type: str, root: Optional[Path] = None) -> str:
    prefix = _TYPE_TO_PREFIX.get(memory_type)
    if prefix is None:
        raise ValueError(f"unknown memory type: {memory_type}")
    d = _type_dir(memory_type, root)
    max_n = 0
    if d.exists():
        for p in d.iterdir():
            if p.suffix != ".yaml" or p.name.endswith(".tmp"):
                continue
            m = re.match(rf"^{prefix}-(\d+)$", p.stem)
            if m:
                n = int(m.group(1))
                if n > max_n:
                    max_n = n
    return f"{prefix}-{max_n + 1:03d}"


def _append_index(
    entry: Dict[str, Any],
    root: Optional[Path] = None,
) -> None:
    """Append a reference to the entry into memory/index.yaml atomically."""
    base = root if root is not None else MEMORY_ROOT
    index_path = base / "index.yaml"
    current: Dict[str, Any] = {"entries": []}
    if index_path.exists():
        with open(index_path, "r", encoding="utf-8") as f:
            current = yaml.safe_load(f) or {"entries": []}
    if "entries" not in current or current["entries"] is None:
        current["entries"] = []
    current["entries"].append(
        {
            "entry_id": entry["entry_id"],
            "type": entry["type"],
            "status": entry["status"],
            "created": entry["created"],
            "source_task_id": entry["source_task_id"],
        }
    )
    tmp = index_path.with_suffix(index_path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(current, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, index_path)


def _agent_role(signing_agent_id: str) -> str:
    """Agent id is '<role>.<name>'; return role."""
    if "." not in signing_agent_id:
        return signing_agent_id
    return signing_agent_id.split(".", 1)[0]


class MemoryWriter:
    """Writes memory entries + supersession markers, signed and atomic."""

    def __init__(self, root: Optional[Path] = None):
        self.root = root

    # ----------- entry construction -----------

    def _build_entry(
        self,
        memory_type: str,
        content: Dict[str, Any],
        source_task_id: str,
        tags: Optional[List[str]],
        confidence: float,
        supersedes_id: Optional[str] = None,
        explicit_entry_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if memory_type not in _TYPE_TO_PREFIX:
            raise ValueError(f"unknown memory type: {memory_type}")
        entry_id = explicit_entry_id or _next_entry_id(memory_type, self.root)
        if not _ENTRY_ID_RE.match(entry_id):
            raise ValueError(f"bad entry_id: {entry_id}")
        status = "pending_review" if memory_type == "reusable_knowledge" else "active"
        entry: Dict[str, Any] = {
            "entry_id": entry_id,
            "type": memory_type,
            "content": content,
            "source_task_id": source_task_id,
            "created": _utc_now_iso(),
            "status": status,
            "supersedes_id": supersedes_id,
            "superseded_by_id": None,
            "tags": tags or [],
            "confidence": confidence,
        }
        return entry

    def _sign_entry(self, entry: Dict[str, Any], signing_agent_id: str) -> Dict[str, Any]:
        private_bytes, _pub = load_keypair(signing_agent_id)
        payload = _canonical_json(_strip(entry, _SIG_EXCLUDE))
        raw = sign(payload, private_bytes)
        entry["signature"] = encode_sig(raw)
        return entry

    # ----------- public api -----------

    def write_entry(
        self,
        memory_type: str,
        content: Dict[str, Any],
        source_task_id: str,
        signing_agent_id: str,
        tags: Optional[List[str]] = None,
        confidence: float = 1.0,
    ) -> Dict[str, Any]:
        """Build, sign, stage, atomically commit a memory entry."""
        entry = self._build_entry(
            memory_type, content, source_task_id, tags, confidence
        )
        self._sign_entry(entry, signing_agent_id)
        return self._commit_single(entry)

    def _commit_single(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        staging = _staging_dir(self.root)
        staged = staging / f"{entry['entry_id']}.yaml"
        _staging_write_yaml(staged, entry)
        final = _type_dir(entry["type"], self.root) / f"{entry['entry_id']}.yaml"
        if final.exists():
            raise MemoryWriterError(f"entry already exists: {final}")
        final.parent.mkdir(parents=True, exist_ok=True)
        _commit_rename(staged, final)
        _append_index(entry, self.root)
        return entry

    def supersede(
        self,
        old_entry_id: str,
        new_content: Dict[str, Any],
        source_task_id: str,
        signing_agent_id: str,
        reason: str,
        tags: Optional[List[str]] = None,
        confidence: float = 1.0,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Atomically write a new entry + supersession marker via batch manifest."""
        memory_type = self._resolve_type_from_entry_id(old_entry_id)

        new_entry = self._build_entry(
            memory_type=memory_type,
            content=new_content,
            source_task_id=source_task_id,
            tags=tags,
            confidence=confidence,
            supersedes_id=old_entry_id,
        )
        self._sign_entry(new_entry, signing_agent_id)

        sup_dir = _supersessions_dir(memory_type, self.root)
        sup_dir.mkdir(parents=True, exist_ok=True)
        marker_id = _next_marker_id(sup_dir)
        marker = _build_marker(
            marker_id=marker_id,
            old_entry_id=old_entry_id,
            new_entry_id=new_entry["entry_id"],
            recorded_by=f"agent:{signing_agent_id}",
            reason=reason,
        )
        marker["signature"] = _sign_marker(marker, signing_agent_id)

        staging = _staging_dir(self.root)
        staged_entry = staging / f"{new_entry['entry_id']}.yaml"
        staged_marker = staging / f"{marker_id}.yaml"
        _staging_write_yaml(staged_entry, new_entry)
        _staging_write_yaml(staged_marker, marker)

        batch_id = "BATCH-" + _utc_now_iso().replace(":", "").replace(".", "") + "-" + _secrets.token_hex(4)
        manifest = {
            "batch_id": batch_id,
            "kind": "supersession",
            "memory_type": memory_type,
            "old_entry_id": old_entry_id,
            "items": [
                {
                    "staged_path": str(staged_entry),
                    "final_path": str(_type_dir(memory_type, self.root) / f"{new_entry['entry_id']}.yaml"),
                    "role": "new_entry",
                },
                {
                    "staged_path": str(staged_marker),
                    "final_path": str(sup_dir / f"{marker_id}.yaml"),
                    "role": "marker",
                },
            ],
            "recorded_by": f"agent:{signing_agent_id}",
            "recorded_at": _utc_now_iso(),
        }
        manifest_staged = staging / f"{batch_id}.batch.yaml"
        _staging_write_yaml(manifest_staged, manifest)

        manifest_done = staging / ".done" / f"{batch_id}.batch.yaml"
        _commit_rename(manifest_staged, manifest_done)

        for item in manifest["items"]:
            final = Path(item["final_path"])
            if final.exists():
                raise MemoryWriterError(f"final path already exists: {final}")
            final.parent.mkdir(parents=True, exist_ok=True)
            _commit_rename(Path(item["staged_path"]), final)

        _append_index(new_entry, self.root)
        return new_entry, marker

    def quarantine(
        self,
        entry_id: str,
        reason: str,
        signing_agent_id: str,
    ) -> Dict[str, Any]:
        """Mark an entry as quarantined. Requires orchestrator role.

        Quarantine is recorded as a special supersession-style marker with
        new_entry_id == old_entry_id (no replacement); the reader still treats
        the entry as resolvable but callers can inspect status by checking
        the marker's reason prefix.
        """
        if _agent_role(signing_agent_id) != "orchestrator":
            raise PermissionError_(
                f"quarantine requires orchestrator role, got {signing_agent_id}"
            )
        memory_type = self._resolve_type_from_entry_id(entry_id)
        sup_dir = _supersessions_dir(memory_type, self.root)
        sup_dir.mkdir(parents=True, exist_ok=True)
        marker_id = _next_marker_id(sup_dir)
        marker = _build_marker(
            marker_id=marker_id,
            old_entry_id=entry_id,
            new_entry_id=entry_id,
            recorded_by=f"agent:{signing_agent_id}",
            reason=f"quarantine: {reason}",
        )
        marker["signature"] = _sign_marker(marker, signing_agent_id)

        staging = _staging_dir(self.root)
        staged_marker = staging / f"{marker_id}.yaml"
        _staging_write_yaml(staged_marker, marker)
        final = sup_dir / f"{marker_id}.yaml"
        _commit_rename(staged_marker, final)
        return marker

    # ----------- helpers -----------

    def _resolve_type_from_entry_id(self, entry_id: str) -> str:
        m = _ENTRY_ID_RE.match(entry_id)
        if not m:
            raise ValueError(f"bad entry_id: {entry_id}")
        prefix = m.group(1)
        memory_type = _PREFIX_TO_TYPE.get(prefix)
        if memory_type is None:
            raise ValueError(f"no memory type for prefix: {prefix}")
        return memory_type


__all__ = [
    "MemoryWriter",
    "MemoryWriterError",
    "PermissionError_",
]
