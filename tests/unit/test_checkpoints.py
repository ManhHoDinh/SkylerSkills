"""Unit tests for step-level checkpoint writer (T-305)."""
from __future__ import annotations

from pathlib import Path

import yaml

from src.checkpoints.writer import (
    list_checkpoints,
    load_last_checkpoint,
    write_checkpoint,
)


def test_write_and_load_last(tmp_path: Path):
    task_id = "TASK-2026-0001"
    for i, step in enumerate(["S001", "S002", "S003"], start=1):
        write_checkpoint(
            task_id=task_id,
            step_id=step,
            inputs_hash=f"sha256:{i:064d}",
            prior_manifest_hash=f"sha256:{(i - 1):064d}",
            root=tmp_path,
        )
    last = load_last_checkpoint(task_id, root=tmp_path)
    assert last is not None
    assert last["step_id"] == "S003"


def test_list_checkpoints_sorted(tmp_path: Path):
    task_id = "TASK-2026-0002"
    for step in ["S002", "S001", "S003"]:
        write_checkpoint(
            task_id=task_id,
            step_id=step,
            inputs_hash="sha256:" + "0" * 64,
            prior_manifest_hash="sha256:" + "0" * 64,
            root=tmp_path,
        )
    items = list_checkpoints(task_id, root=tmp_path)
    assert [c["step_id"] for c in items] == ["S001", "S002", "S003"]


def test_atomic_write_no_tmp_remains(tmp_path: Path):
    task_id = "TASK-2026-0003"
    write_checkpoint(
        task_id=task_id,
        step_id="S001",
        inputs_hash="sha256:" + "a" * 64,
        prior_manifest_hash="sha256:" + "0" * 64,
        root=tmp_path,
    )
    files = list((tmp_path / task_id).iterdir())
    assert any(p.name == "S001.yaml" for p in files)
    assert not any(p.name.endswith(".tmp") for p in files)


def test_recovery_walk(tmp_path: Path):
    task_id = "TASK-2026-0004"
    write_checkpoint(task_id, "S001", "sha256:" + "1" * 64, "sha256:" + "0" * 64, root=tmp_path)
    write_checkpoint(task_id, "S002", "sha256:" + "2" * 64, "sha256:" + "1" * 64, root=tmp_path)

    items = list_checkpoints(task_id, root=tmp_path)
    cur = "sha256:" + "0" * 64
    for cp in items:
        assert cp["prior_manifest_hash"] == cur
        cur = cp["inputs_hash"]


def test_loaded_yaml_has_required_fields(tmp_path: Path):
    task_id = "TASK-2026-0005"
    target = write_checkpoint(
        task_id=task_id,
        step_id="S001",
        inputs_hash="sha256:" + "f" * 64,
        prior_manifest_hash="sha256:" + "e" * 64,
        env_snapshot_ref="state/env-snapshots/abc",
        root=tmp_path,
    )
    with open(target) as f:
        payload = yaml.safe_load(f)
    for key in ("step_id", "inputs_hash", "prior_manifest_hash", "env_snapshot_ref", "at"):
        assert key in payload


def test_load_last_returns_none_when_missing(tmp_path: Path):
    assert load_last_checkpoint("TASK-2026-9999", root=tmp_path) is None
