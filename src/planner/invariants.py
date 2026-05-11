"""Planner-time time-bound invariant check (T-304 / AC-014).

Encodes the three ordering invariants from RFC I-3 / Section 17 glossary:

  1. lease_ttl_seconds >= heartbeat_interval * 2 AND >= 60
  2. max_runtime_seconds <= lease_ttl_seconds - 30
  3. max_wall_minutes * 60 >= sum(steps[*].estimated_minutes) * 60
     AND max_wall_minutes * 60 > max_runtime_seconds
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional


@dataclass(frozen=True)
class Violation:
    id: str
    statement: str
    expected: str
    actual: str


def _get_max_runtime_seconds(plan: Mapping[str, Any]) -> Optional[int]:
    if "max_runtime_seconds" in plan and plan["max_runtime_seconds"] is not None:
        return int(plan["max_runtime_seconds"])
    exec_block = plan.get("execution")
    if isinstance(exec_block, Mapping) and exec_block.get("max_runtime_seconds") is not None:
        return int(exec_block["max_runtime_seconds"])
    return None


def _sum_step_minutes(plan: Mapping[str, Any]) -> int:
    steps = plan.get("steps") or []
    total = 0
    for step in steps:
        if not isinstance(step, Mapping):
            continue
        v = step.get("estimated_minutes")
        if v is None:
            continue
        total += int(v)
    return total


def _get_max_wall_minutes(task: Mapping[str, Any]) -> Optional[int]:
    budget = task.get("budget")
    if isinstance(budget, Mapping) and budget.get("max_wall_minutes") is not None:
        return int(budget["max_wall_minutes"])
    if task.get("max_wall_minutes") is not None:
        return int(task["max_wall_minutes"])
    return None


def check_time_bounds(
    plan: Mapping[str, Any],
    task: Mapping[str, Any],
    lock_defaults: Mapping[str, Any],
) -> list[Violation]:
    lease_ttl = int(
        plan.get("lease_ttl_seconds")
        or task.get("lease_ttl_seconds")
        or lock_defaults.get("lease_ttl_seconds", 0)
    )
    heartbeat = int(
        plan.get("heartbeat_interval")
        or plan.get("heartbeat_interval_seconds")
        or lock_defaults.get("heartbeat_interval")
        or lock_defaults.get("heartbeat_interval_seconds", 0)
    )
    max_runtime = _get_max_runtime_seconds(plan) or 0
    max_wall_minutes = _get_max_wall_minutes(task) or 0
    sum_step_minutes = _sum_step_minutes(plan)

    violations: list[Violation] = []

    if not (lease_ttl >= heartbeat * 2 and lease_ttl >= 60):
        violations.append(
            Violation(
                id="TB-LEASE-MIN",
                statement="lease_ttl_seconds >= heartbeat_interval * 2 AND >= 60",
                expected=f"lease_ttl_seconds >= max({heartbeat * 2}, 60)",
                actual=f"lease_ttl_seconds={lease_ttl}, heartbeat_interval={heartbeat}",
            )
        )

    if not (max_runtime <= lease_ttl - 30):
        violations.append(
            Violation(
                id="TB-RUNTIME-LEASE",
                statement="max_runtime_seconds <= lease_ttl_seconds - 30",
                expected=f"max_runtime_seconds <= {lease_ttl - 30}",
                actual=f"max_runtime_seconds={max_runtime}, lease_ttl_seconds={lease_ttl}",
            )
        )

    if not (max_wall_minutes * 60 >= sum_step_minutes * 60):
        violations.append(
            Violation(
                id="TB-WALL-STEPS",
                statement="max_wall_minutes * 60 >= sum(steps[*].estimated_minutes) * 60",
                expected=f"max_wall_minutes * 60 >= {sum_step_minutes * 60}",
                actual=f"max_wall_minutes={max_wall_minutes}, sum_step_minutes={sum_step_minutes}",
            )
        )

    if not (max_wall_minutes * 60 > max_runtime):
        violations.append(
            Violation(
                id="TB-WALL-RUNTIME",
                statement="max_wall_minutes * 60 > max_runtime_seconds",
                expected=f"max_wall_minutes * 60 > {max_runtime}",
                actual=f"max_wall_minutes={max_wall_minutes}, max_runtime_seconds={max_runtime}",
            )
        )

    return violations
