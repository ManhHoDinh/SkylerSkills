"""Lifecycle state machine for tasks (T-201).

Implements Section 3.1 of plans/ai-skills-repository-system-design.md.
11 states, 18 transition events, 26 documented transitions.
"""
from __future__ import annotations

from collections import deque
from enum import Enum
from typing import Iterable


class TaskState(str, Enum):
    REQUESTED = "REQUESTED"
    PLANNING = "PLANNING"
    PLAN_REVIEW = "PLAN_REVIEW"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    VALIDATING = "VALIDATING"
    OUTPUT_REVIEW = "OUTPUT_REVIEW"
    ARCHIVED = "ARCHIVED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


class TransitionEvent(str, Enum):
    planner_claimed = "planner_claimed"
    plan_emitted = "plan_emitted"
    plan_rejected_revise = "plan_rejected_revise"
    plan_approved = "plan_approved"
    plan_rejected_terminal = "plan_rejected_terminal"
    executor_claimed = "executor_claimed"
    execution_complete = "execution_complete"
    blocker_raised = "blocker_raised"
    blocker_resolved = "blocker_resolved"
    unrecoverable_error = "unrecoverable_error"
    validation_passed = "validation_passed"
    validation_failed_retry = "validation_failed_retry"
    validation_failed_terminal = "validation_failed_terminal"
    review_approved = "review_approved"
    review_revise = "review_revise"
    review_rejected_terminal = "review_rejected_terminal"
    user_cancelled = "user_cancelled"
    lease_expired_reclaim = "lease_expired_reclaim"


class InvalidTransition(Exception):
    pass


TERMINAL_STATES: frozenset[TaskState] = frozenset(
    {TaskState.ARCHIVED, TaskState.FAILED, TaskState.CANCELLED}
)
BLOCKED_STATES: frozenset[TaskState] = frozenset({TaskState.BLOCKED})


def _t(
    src: TaskState, on: TransitionEvent, dst: TaskState
) -> tuple[tuple[TaskState, TransitionEvent], TaskState]:
    return ((src, on), dst)


TRANSITIONS: dict[tuple[TaskState, TransitionEvent], TaskState] = dict(
    [
        _t(TaskState.REQUESTED, TransitionEvent.planner_claimed, TaskState.PLANNING),
        _t(TaskState.PLANNING, TransitionEvent.plan_emitted, TaskState.PLAN_REVIEW),
        _t(TaskState.PLAN_REVIEW, TransitionEvent.plan_rejected_revise, TaskState.PLANNING),
        _t(TaskState.PLAN_REVIEW, TransitionEvent.plan_approved, TaskState.APPROVED),
        _t(TaskState.PLAN_REVIEW, TransitionEvent.plan_rejected_terminal, TaskState.FAILED),
        _t(TaskState.APPROVED, TransitionEvent.executor_claimed, TaskState.EXECUTING),
        _t(TaskState.EXECUTING, TransitionEvent.execution_complete, TaskState.VALIDATING),
        _t(TaskState.EXECUTING, TransitionEvent.blocker_raised, TaskState.BLOCKED),
        _t(TaskState.EXECUTING, TransitionEvent.unrecoverable_error, TaskState.FAILED),
        _t(TaskState.BLOCKED, TransitionEvent.blocker_resolved, TaskState.EXECUTING),
        _t(TaskState.VALIDATING, TransitionEvent.validation_passed, TaskState.OUTPUT_REVIEW),
        _t(TaskState.VALIDATING, TransitionEvent.validation_failed_retry, TaskState.EXECUTING),
        _t(TaskState.VALIDATING, TransitionEvent.validation_failed_terminal, TaskState.FAILED),
        _t(TaskState.OUTPUT_REVIEW, TransitionEvent.review_approved, TaskState.ARCHIVED),
        _t(TaskState.OUTPUT_REVIEW, TransitionEvent.review_revise, TaskState.EXECUTING),
        _t(TaskState.OUTPUT_REVIEW, TransitionEvent.review_rejected_terminal, TaskState.FAILED),
        _t(TaskState.REQUESTED, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.PLANNING, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.PLAN_REVIEW, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.APPROVED, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.EXECUTING, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.VALIDATING, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.OUTPUT_REVIEW, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.BLOCKED, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        _t(TaskState.EXECUTING, TransitionEvent.lease_expired_reclaim, TaskState.EXECUTING),
    ]
)


def is_terminal(state: TaskState) -> bool:
    return state in TERMINAL_STATES


def is_blocked(state: TaskState) -> bool:
    return state in BLOCKED_STATES


def apply(current_state: TaskState, event: TransitionEvent) -> TaskState:
    key = (current_state, event)
    if key not in TRANSITIONS:
        raise InvalidTransition(
            f"no transition defined: from={current_state.value} on={event.value}"
        )
    return TRANSITIONS[key]


def unreachable_states() -> list[TaskState]:
    reachable: set[TaskState] = {TaskState.REQUESTED}
    queue: deque[TaskState] = deque([TaskState.REQUESTED])
    while queue:
        s = queue.popleft()
        for (src, _ev), dst in TRANSITIONS.items():
            if src == s and dst not in reachable:
                reachable.add(dst)
                queue.append(dst)
    return [s for s in TaskState if s not in reachable]


def all_terminal_paths(max_depth: int = 12) -> set[tuple[TaskState, ...]]:
    """Return set of state-sequence tuples from REQUESTED ending in a terminal state.

    Uses bounded DFS to avoid infinite loops (cycles via retry edges).
    """
    paths: set[tuple[TaskState, ...]] = set()
    stack: list[tuple[TaskState, tuple[TaskState, ...], frozenset[TaskState]]] = [
        (TaskState.REQUESTED, (TaskState.REQUESTED,), frozenset({TaskState.REQUESTED}))
    ]
    while stack:
        cur, path, visited = stack.pop()
        if is_terminal(cur):
            paths.add(path)
            continue
        if len(path) >= max_depth:
            continue
        for (src, _ev), dst in TRANSITIONS.items():
            if src != cur:
                continue
            if dst in visited:
                continue
            stack.append((dst, path + (dst,), visited | {dst}))
    return paths
