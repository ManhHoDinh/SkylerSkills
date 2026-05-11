"""Step-level checkpoint writer (T-305).

Writes checkpoint YAML files under state/checkpoints/<task_id>/<step_id>.yaml using
temp+atomic-rename to make recovery safe across crashes.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

CHECKPOINT_ROOT = Path("state/checkpoints")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _checkpoint_dir(task_id: str, root: Optional[Path] = None) -> Path:
    base = root if root is not None else CHECKPOINT_ROOT
    return base / task_id


def _atomic_write_yaml(target: Path, payload: dict) -> None:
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


def write_checkpoint(
    task_id: str,
    step_id: str,
    inputs_hash: str,
    prior_manifest_hash: str,
    env_snapshot_ref: Optional[str] = None,
    root: Optional[Path] = None,
    at: Optional[str] = None,
) -> Path:
    payload = {
        "step_id": step_id,
        "inputs_hash": inputs_hash,
        "prior_manifest_hash": prior_manifest_hash,
        "env_snapshot_ref": env_snapshot_ref,
        "at": at or _utc_now_iso(),
    }
    target = _checkpoint_dir(task_id, root) / f"{step_id}.yaml"
    _atomic_write_yaml(target, payload)
    return target


def list_checkpoints(task_id: str, root: Optional[Path] = None) -> list[dict]:
    d = _checkpoint_dir(task_id, root)
    if not d.exists():
        return []
    results: list[dict] = []
    for p in sorted(d.iterdir()):
        if p.suffix != ".yaml":
            continue
        if p.name.endswith(".tmp"):
            continue
        with open(p, "r", encoding="utf-8") as f:
            results.append(yaml.safe_load(f))
    results.sort(key=lambda r: str(r.get("step_id", "")))
    return results


def load_last_checkpoint(task_id: str, root: Optional[Path] = None) -> Optional[dict]:
    items = list_checkpoints(task_id, root)
    if not items:
        return None
    return items[-1]
