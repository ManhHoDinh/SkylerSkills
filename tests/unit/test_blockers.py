"""Unit tests for the blocker manager (T-307)."""
from __future__ import annotations

from pathlib import Path

import yaml

from src.blockers.manager import (
    list_open_blockers,
    raise_blocker,
    resolve_blocker,
)


def _raise(tmp_path: Path, task_id: str, step_id: str = "S001"):
    return raise_blocker(
        task_id=task_id,
        step_id=step_id,
        raised_by="agent:executor.x",
        category="needs_input",
        description="missing creds",
        needs_from="user",
        unblock_criteria="add API key",
        root=tmp_path,
    )


def test_raise_blocker_writes_file(tmp_path: Path):
    path = _raise(tmp_path, "TASK-2026-0010")
    assert path.exists()
    payload = yaml.safe_load(path.read_text())
    assert payload["task_id"] == "TASK-2026-0010"
    assert payload["resolved_by"] is None


def test_resolve_blocker_updates_fields(tmp_path: Path):
    _raise(tmp_path, "TASK-2026-0011")
    resolve_blocker(
        task_id="TASK-2026-0011",
        resolved_by="user:alice",
        ref="reviews/blockers/TASK-2026-0011.md",
        root=tmp_path,
    )
    p = tmp_path / "TASK-2026-0011" / "blocker.yaml"
    payload = yaml.safe_load(p.read_text())
    assert payload["resolved_by"] == "user:alice"
    assert payload["resolution_ref"].endswith(".md")
    assert payload["resolved_at"] is not None


def test_list_open_blockers_filters_resolved(tmp_path: Path):
    _raise(tmp_path, "TASK-2026-0012")
    _raise(tmp_path, "TASK-2026-0013")
    resolve_blocker("TASK-2026-0013", "user:bob", "ref://x", root=tmp_path)
    open_items = list_open_blockers(root=tmp_path)
    ids = [b["task_id"] for b in open_items]
    assert "TASK-2026-0012" in ids
    assert "TASK-2026-0013" not in ids


def test_list_open_blockers_empty_when_root_missing(tmp_path: Path):
    assert list_open_blockers(root=tmp_path / "does-not-exist") == []
