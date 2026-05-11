"""Memory reader: resolves the current entry by walking supersession markers (T-217).

Algorithm (per task #4 description):
  1. Load entry at memory/<type>/<entry_id>.yaml
  2. Loop: marker = find_marker_for(entry.entry_id, type)
     - if None: return entry (this is current)
     - else verify signature (raise TamperingError if invalid)
     - load marker.new_entry_id and repeat
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml

from .marker import (
    TYPE_TO_DIR,
    find_marker_for,
    verify_marker_signature,
    _type_dir,
)


class TamperingError(Exception):
    """Raised when a supersession marker exists but its signature does not verify."""


class CycleError(Exception):
    """Raised when supersession markers form a cycle."""


def _entry_path(entry_id: str, memory_type: str, root: Optional[Path] = None) -> Path:
    return _type_dir(memory_type, root) / f"{entry_id}.yaml"


def _load_entry(entry_id: str, memory_type: str, root: Optional[Path] = None) -> Dict[str, Any]:
    path = _entry_path(entry_id, memory_type, root)
    if not path.exists():
        raise FileNotFoundError(f"memory entry not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def read_current(
    entry_id: str,
    memory_type: str,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Resolve the current entry, walking supersession markers."""
    seen = set()
    current_id = entry_id
    while True:
        if current_id in seen:
            raise CycleError(f"supersession cycle detected through {current_id}")
        seen.add(current_id)
        entry = _load_entry(current_id, memory_type, root)
        marker = find_marker_for(entry["entry_id"], memory_type, root)
        if marker is None:
            return entry
        if not verify_marker_signature(marker):
            raise TamperingError(
                f"marker {marker.get('marker_id')} signature failed"
            )
        current_id = marker["new_entry_id"]


def list_active(
    memory_type: str,
    root: Optional[Path] = None,
) -> Iterable[Dict[str, Any]]:
    """Yield current entries for the given memory_type.

    An entry is current if no marker supersedes it.
    """
    d = _type_dir(memory_type, root)
    if not d.exists():
        return
    for p in sorted(d.iterdir()):
        if p.suffix != ".yaml" or p.name.endswith(".tmp"):
            continue
        with open(p, "r", encoding="utf-8") as f:
            entry = yaml.safe_load(f)
        if find_marker_for(entry["entry_id"], memory_type, root) is None:
            yield entry


def history_chain(
    entry_id: str,
    memory_type: str,
    root: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Walk from a root entry through supersessions to the current entry.

    Returns the list of entries from oldest to newest along the chain.
    """
    chain: List[Dict[str, Any]] = []
    seen = set()
    current_id = entry_id
    while True:
        if current_id in seen:
            raise CycleError(f"supersession cycle detected through {current_id}")
        seen.add(current_id)
        entry = _load_entry(current_id, memory_type, root)
        chain.append(entry)
        marker = find_marker_for(entry["entry_id"], memory_type, root)
        if marker is None:
            return chain
        if not verify_marker_signature(marker):
            raise TamperingError(
                f"marker {marker.get('marker_id')} signature failed"
            )
        current_id = marker["new_entry_id"]


__all__ = [
    "TamperingError",
    "CycleError",
    "read_current",
    "list_active",
    "history_chain",
    "TYPE_TO_DIR",
]
