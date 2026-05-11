"""Integration test for harness/e2e.sh (T-301).

Asserts:
  * harness/e2e.sh exits 0
  * the produced state.jsonl chain validates via tools/verify-chain
  * the manifest of expected artifacts is present
  * artifact hashes are consistent (re-hashable)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


HARNESS = _ROOT / "harness" / "e2e.sh"
VERIFY_CHAIN = _ROOT / "tools" / "verify-chain"


EXPECTED_FILES: tuple[str, ...] = (
    "state/tasks.state.jsonl",
    "tasks/inbox/REQ-2026-0001.yaml",
    "tasks/planned/TASK-2026-0001/plan.yaml",
    "tasks/done/TASK-2026-0001/summary.yaml",
    "reviews/plan-reviews/PLAN-2026-0001/1.yaml",
    "artifacts/TASK-2026-0001/STEP-001/placeholder.txt",
    "memory/decisions/ADR-001.yaml",
    "memory/index.yaml",
    "catalog/skills.index.yaml",
    "catalog/artifacts.index.yaml",
    "catalog/memory.index.yaml",
    "catalog/decisions.index.yaml",
    "ops/.catalog-hash",
)


@pytest.fixture
def work_dir(tmp_path):
    return tmp_path / "e2e"


def _run_harness(work_dir: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", str(_ROOT))
    return subprocess.run(
        [
            str(HARNESS),
            "--work-dir", str(work_dir),
            "--keep-work-dir",
            "--ack-deadline", "10.0",
        ],
        capture_output=True,
        text=True,
        env=env,
    )


def test_harness_exits_zero(work_dir):
    res = _run_harness(work_dir)
    assert res.returncode == 0, f"harness exit={res.returncode}\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}"


def test_harness_produces_expected_artifacts(work_dir):
    res = _run_harness(work_dir)
    assert res.returncode == 0, res.stderr
    missing: list[str] = []
    for rel in EXPECTED_FILES:
        if not (work_dir / rel).exists():
            missing.append(rel)
    assert not missing, f"missing expected artifacts: {missing}"


def test_harness_state_chain_validates(work_dir):
    res = _run_harness(work_dir)
    assert res.returncode == 0, res.stderr
    chain = work_dir / "state" / "tasks.state.jsonl"
    assert chain.exists(), "no state.jsonl produced"
    # The harness already runs verify-chain internally; re-running here is
    # belt + braces to catch regressions if the harness ever stops checking.
    proc = subprocess.run(
        [sys.executable, str(VERIFY_CHAIN), str(chain)],
        capture_output=True, text=True, cwd=str(work_dir),
    )
    assert proc.returncode == 0, (
        f"verify-chain exit={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )


def test_harness_state_chain_covers_full_lifecycle(work_dir):
    res = _run_harness(work_dir)
    assert res.returncode == 0, res.stderr
    chain = (work_dir / "state" / "tasks.state.jsonl").read_text("utf-8").strip().splitlines()
    transitions = [json.loads(line) for line in chain if line.strip()]
    states = [(t.get("from"), t.get("to"), t.get("on")) for t in transitions]
    expected_sequence = [
        ("REQUESTED", "PLANNING", "planner_claimed"),
        ("PLANNING", "PLAN_REVIEW", "plan_emitted"),
        ("PLAN_REVIEW", "APPROVED", "plan_approved"),
        ("APPROVED", "EXECUTING", "executor_claimed"),
        ("EXECUTING", "VALIDATING", "execution_complete"),
        ("VALIDATING", "OUTPUT_REVIEW", "validation_passed"),
        ("OUTPUT_REVIEW", "ARCHIVED", "review_approved"),
    ]
    assert states == expected_sequence, f"unexpected state chain: {states}"


def test_harness_archive_summary_records_memory_writes(work_dir):
    res = _run_harness(work_dir)
    assert res.returncode == 0, res.stderr
    import yaml

    summary = yaml.safe_load(
        (work_dir / "tasks/done/TASK-2026-0001/summary.yaml").read_text("utf-8")
    )
    assert summary["task_id"] == "TASK-2026-0001"
    assert summary["plan_id"] == "PLAN-2026-0001"
    assert summary["outcome"] == "success"
    assert summary["memory_updates"], "summary should record memory_updates request"

    adr = yaml.safe_load(
        (work_dir / "memory/decisions/ADR-001.yaml").read_text("utf-8")
    )
    assert adr["entry_id"] == "ADR-001"
    assert adr["type"] == "decision"
    assert adr["source_task_id"] == "TASK-2026-0001"
    assert adr["signature"].startswith("ed25519:")


def test_harness_catalog_hash_matches_indices(work_dir):
    import hashlib

    res = _run_harness(work_dir)
    assert res.returncode == 0, res.stderr
    indices = (
        "skills.index.yaml",
        "artifacts.index.yaml",
        "memory.index.yaml",
        "decisions.index.yaml",
    )
    h = hashlib.sha256()
    for name in indices:
        p = work_dir / "catalog" / name
        h.update(name.encode("utf-8")); h.update(b"\x00")
        h.update(p.read_bytes()); h.update(b"\x00")
    expected = "sha256:" + h.hexdigest()
    actual = (work_dir / "ops/.catalog-hash").read_text("utf-8").strip()
    assert actual == expected, (
        f"catalog hash mismatch:\n  expected={expected}\n  actual  ={actual}"
    )
