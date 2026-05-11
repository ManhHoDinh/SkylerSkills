"""Unit tests for src.scheduler.parallel (T-306)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.scheduler.parallel import CycleError, ParallelScheduler  # noqa: E402


def _step(
    step_id: str,
    depends_on: List[str] | None = None,
    parallel_safe: bool = True,
) -> Dict[str, Any]:
    return {
        "step_id": step_id,
        "action": f"do {step_id}",
        "depends_on": depends_on or [],
        "parallel_safe": parallel_safe,
    }


def _ids(batches):
    """Normalize batches into list[list[str]]; batches may be list of strings OR list of dicts."""
    out = []
    for b in batches:
        items = b if isinstance(b, list) else [b]
        ids = []
        for it in items:
            ids.append(it["step_id"] if isinstance(it, dict) else it)
        out.append(ids)
    return out


def test_single_step_one_batch():
    sched = ParallelScheduler()
    out = sched.schedule([_step("STEP-001")])
    assert _ids(out) == [["STEP-001"]]


def test_independent_parallel_steps_within_cap_one_batch():
    sched = ParallelScheduler(max_concurrent_per_task=4)
    steps = [_step(f"STEP-{i:03d}") for i in range(1, 4)]
    out = _ids(sched.schedule(steps))
    assert len(out) == 1
    assert sorted(out[0]) == ["STEP-001", "STEP-002", "STEP-003"]


def test_cap_chunks_a_batch():
    sched = ParallelScheduler(max_concurrent_per_task=2)
    steps = [_step(f"STEP-{i:03d}") for i in range(1, 6)]
    out = _ids(sched.schedule(steps))
    sizes = [len(b) for b in out]
    assert max(sizes) <= 2
    flat = [sid for b in out for sid in b]
    assert sorted(flat) == [f"STEP-{i:03d}" for i in range(1, 6)]


def test_dependencies_create_layers():
    sched = ParallelScheduler(max_concurrent_per_task=4)
    steps = [
        _step("STEP-001"),
        _step("STEP-002", depends_on=["STEP-001"]),
        _step("STEP-003", depends_on=["STEP-001"]),
        _step("STEP-004", depends_on=["STEP-002", "STEP-003"]),
    ]
    out = _ids(sched.schedule(steps))
    # Layer 0: 001. Layer 1: 002 + 003 (parallel). Layer 2: 004.
    flat_indices = {sid: i for i, b in enumerate(out) for sid in b}
    assert flat_indices["STEP-001"] < flat_indices["STEP-002"]
    assert flat_indices["STEP-001"] < flat_indices["STEP-003"]
    assert flat_indices["STEP-002"] < flat_indices["STEP-004"]
    assert flat_indices["STEP-003"] < flat_indices["STEP-004"]


def test_non_parallel_safe_step_solo():
    sched = ParallelScheduler(max_concurrent_per_task=4)
    steps = [
        _step("STEP-001", parallel_safe=False),
        _step("STEP-002", parallel_safe=False),
    ]
    out = _ids(sched.schedule(steps))
    assert max(len(b) for b in out) == 1


def test_dependency_graph_resource_edges_do_not_serialize():
    sched = ParallelScheduler(max_concurrent_per_task=4)
    steps = [_step("STEP-001"), _step("STEP-002")]
    dg = {
        "nodes": ["STEP-001", "STEP-002"],
        "edges": [{"from": "STEP-001", "to": "STEP-002", "type": "resource"}],
    }
    out = _ids(sched.schedule(steps, dependency_graph=dg))
    assert len(out) == 1


def test_dependency_graph_ordering_edges_force_layers():
    sched = ParallelScheduler(max_concurrent_per_task=4)
    steps = [_step("STEP-001"), _step("STEP-002")]
    dg = {
        "nodes": ["STEP-001", "STEP-002"],
        "edges": [{"from": "STEP-001", "to": "STEP-002", "type": "ordering"}],
    }
    out = _ids(sched.schedule(steps, dependency_graph=dg))
    assert out == [["STEP-001"], ["STEP-002"]]


def test_cycle_raises():
    sched = ParallelScheduler(max_concurrent_per_task=4)
    steps = [
        _step("STEP-001", depends_on=["STEP-002"]),
        _step("STEP-002", depends_on=["STEP-001"]),
    ]
    with pytest.raises(CycleError):
        sched.schedule(steps)


def test_max_concurrent_override_via_call_kwarg():
    sched = ParallelScheduler(max_concurrent_per_task=10)
    steps = [_step(f"STEP-{i:03d}") for i in range(1, 5)]
    out = _ids(sched.schedule(steps, max_concurrent_per_task=2))
    assert max(len(b) for b in out) == 2
