"""Blocker manager (T-307).

Writes blocker YAML files under tasks/blocked/<task_id>/blocker.yaml and exposes
helpers for raise / resolve / list-open.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

BLOCKER_ROOT = Path("tasks/blocked")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _blocker_path(task_id: str, root: Optional[Path] = None) -> Path:
    base = root if root is not None else BLOCKER_ROOT
    return base / task_id / "blocker.yaml"


def _atomic_write_yaml(target: Path, payload: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(payload, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)


def raise_blocker(
    task_id: str,
    step_id: str,
    raised_by: str,
    category: str,
    description: str,
    needs_from: str,
    unblock_criteria: str,
    root: Optional[Path] = None,
    at: Optional[str] = None,
) -> Path:
    payload = {
        "task_id": task_id,
        "step_id": step_id,
        "raised_by": raised_by,
        "raised_at": at or _utc_now_iso(),
        "category": category,
        "description": description,
        "needs_from": needs_from,
        "unblock_criteria": unblock_criteria,
        "resolved_by": None,
        "resolved_at": None,
        "resolution_ref": None,
    }
    target = _blocker_path(task_id, root)
    _atomic_write_yaml(target, payload)
    return target


def resolve_blocker(
    task_id: str,
    resolved_by: str,
    ref: str,
    root: Optional[Path] = None,
    at: Optional[str] = None,
) -> Path:
    target = _blocker_path(task_id, root)
    if not target.exists():
        raise FileNotFoundError(f"no blocker for task {task_id}")
    with open(target, "r", encoding="utf-8") as f:
        payload = yaml.safe_load(f) or {}
    payload["resolved_by"] = resolved_by
    payload["resolved_at"] = at or _utc_now_iso()
    payload["resolution_ref"] = ref
    _atomic_write_yaml(target, payload)
    return target


def list_open_blockers(root: Optional[Path] = None) -> list[dict]:
    base = root if root is not None else BLOCKER_ROOT
    if not base.exists():
        return []
    open_items: list[dict] = []
    for task_dir in sorted(base.iterdir()):
        if not task_dir.is_dir():
            continue
        p = task_dir / "blocker.yaml"
        if not p.exists():
            continue
        with open(p, "r", encoding="utf-8") as f:
            payload = yaml.safe_load(f) or {}
        if not payload.get("resolved_by"):
            open_items.append(payload)
    return open_items
