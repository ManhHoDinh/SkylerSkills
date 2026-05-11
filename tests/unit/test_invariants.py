"""Unit tests for planner-time time-bound invariants (T-304 / AC-014)."""
from __future__ import annotations

from src.planner.invariants import check_time_bounds


LOCK_DEFAULTS = {"lease_ttl_seconds": 600, "heartbeat_interval": 60}


def _valid_plan() -> dict:
    return {
        "lease_ttl_seconds": 600,
        "heartbeat_interval": 60,
        "max_runtime_seconds": 300,
        "steps": [
            {"step_id": "S001", "estimated_minutes": 5},
            {"step_id": "S002", "estimated_minutes": 10},
        ],
    }


def _valid_task() -> dict:
    return {"budget": {"max_wall_minutes": 60}}


def test_valid_plan_no_violations():
    v = check_time_bounds(_valid_plan(), _valid_task(), LOCK_DEFAULTS)
    assert v == []


def test_lease_too_short():
    plan = _valid_plan()
    plan["lease_ttl_seconds"] = 30
    plan["heartbeat_interval"] = 60
    v = check_time_bounds(plan, _valid_task(), LOCK_DEFAULTS)
    ids = [x.id for x in v]
    assert "TB-LEASE-MIN" in ids


def test_runtime_too_long_relative_to_lease():
    plan = _valid_plan()
    plan["max_runtime_seconds"] = 600
    v = check_time_bounds(plan, _valid_task(), LOCK_DEFAULTS)
    ids = [x.id for x in v]
    assert "TB-RUNTIME-LEASE" in ids


def test_wall_too_short_for_steps():
    plan = _valid_plan()
    task = {"budget": {"max_wall_minutes": 5}}
    v = check_time_bounds(plan, task, LOCK_DEFAULTS)
    ids = [x.id for x in v]
    assert "TB-WALL-STEPS" in ids


def test_wall_must_exceed_runtime():
    plan = _valid_plan()
    plan["max_runtime_seconds"] = 590
    task = {"budget": {"max_wall_minutes": 1}}
    v = check_time_bounds(plan, task, LOCK_DEFAULTS)
    ids = [x.id for x in v]
    assert "TB-WALL-RUNTIME" in ids


def test_violation_has_expected_and_actual():
    plan = _valid_plan()
    plan["lease_ttl_seconds"] = 10
    plan["heartbeat_interval"] = 60
    v = check_time_bounds(plan, _valid_task(), LOCK_DEFAULTS)
    assert v
    first = v[0]
    assert first.statement
    assert first.expected
    assert first.actual
