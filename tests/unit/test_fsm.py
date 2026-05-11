"""Unit tests for the lifecycle FSM (T-201)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.state_machine.fsm import (
    TRANSITIONS,
    InvalidTransition,
    TaskState,
    TransitionEvent,
    all_terminal_paths,
    apply,
    is_blocked,
    is_terminal,
    unreachable_states,
)

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def _schema_enum(schema_file: str, *path: str) -> list[str]:
    data = json.loads((SCHEMA_DIR / schema_file).read_text())
    cur = data
    for key in path:
        cur = cur[key]
    return cur["enum"]


def test_eleven_states_match_schema():
    schema_states = [s for s in _schema_enum("task.schema.json", "properties", "state")]
    assert len(TaskState) == 11
    assert set(s.value for s in TaskState) == set(schema_states)


def test_eighteen_events_match_schema():
    schema_events = _schema_enum("state-transition.schema.json", "properties", "on")
    assert len(TransitionEvent) == 18
    assert set(e.value for e in TransitionEvent) == set(schema_events)


def test_transitions_table_has_at_least_24_entries():
    assert len(TRANSITIONS) >= 24


def test_all_transitions_target_valid_states():
    for (src, ev), dst in TRANSITIONS.items():
        assert isinstance(src, TaskState)
        assert isinstance(ev, TransitionEvent)
        assert isinstance(dst, TaskState)


def test_documented_transitions_present():
    expected_pairs = [
        (TaskState.REQUESTED, TransitionEvent.planner_claimed, TaskState.PLANNING),
        (TaskState.PLANNING, TransitionEvent.plan_emitted, TaskState.PLAN_REVIEW),
        (TaskState.PLAN_REVIEW, TransitionEvent.plan_rejected_revise, TaskState.PLANNING),
        (TaskState.PLAN_REVIEW, TransitionEvent.plan_approved, TaskState.APPROVED),
        (TaskState.PLAN_REVIEW, TransitionEvent.plan_rejected_terminal, TaskState.FAILED),
        (TaskState.APPROVED, TransitionEvent.executor_claimed, TaskState.EXECUTING),
        (TaskState.EXECUTING, TransitionEvent.execution_complete, TaskState.VALIDATING),
        (TaskState.EXECUTING, TransitionEvent.blocker_raised, TaskState.BLOCKED),
        (TaskState.EXECUTING, TransitionEvent.unrecoverable_error, TaskState.FAILED),
        (TaskState.BLOCKED, TransitionEvent.blocker_resolved, TaskState.EXECUTING),
        (TaskState.VALIDATING, TransitionEvent.validation_passed, TaskState.OUTPUT_REVIEW),
        (TaskState.VALIDATING, TransitionEvent.validation_failed_retry, TaskState.EXECUTING),
        (TaskState.VALIDATING, TransitionEvent.validation_failed_terminal, TaskState.FAILED),
        (TaskState.OUTPUT_REVIEW, TransitionEvent.review_approved, TaskState.ARCHIVED),
        (TaskState.OUTPUT_REVIEW, TransitionEvent.review_revise, TaskState.EXECUTING),
        (TaskState.OUTPUT_REVIEW, TransitionEvent.review_rejected_terminal, TaskState.FAILED),
        (TaskState.REQUESTED, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.PLANNING, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.PLAN_REVIEW, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.APPROVED, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.EXECUTING, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.VALIDATING, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.OUTPUT_REVIEW, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.BLOCKED, TransitionEvent.user_cancelled, TaskState.CANCELLED),
        (TaskState.EXECUTING, TransitionEvent.lease_expired_reclaim, TaskState.EXECUTING),
    ]
    for src, ev, dst in expected_pairs:
        assert (src, ev) in TRANSITIONS, f"missing transition: ({src.value}, {ev.value})"
        assert TRANSITIONS[(src, ev)] == dst


def test_unreachable_states_empty():
    assert unreachable_states() == []


def test_apply_valid():
    assert apply(TaskState.REQUESTED, TransitionEvent.planner_claimed) == TaskState.PLANNING


def test_apply_invalid_raises():
    with pytest.raises(InvalidTransition):
        apply(TaskState.REQUESTED, TransitionEvent.execution_complete)


def test_apply_terminal_state_invalid():
    with pytest.raises(InvalidTransition):
        apply(TaskState.ARCHIVED, TransitionEvent.user_cancelled)


def test_is_terminal_and_is_blocked():
    assert is_terminal(TaskState.ARCHIVED)
    assert is_terminal(TaskState.FAILED)
    assert is_terminal(TaskState.CANCELLED)
    assert not is_terminal(TaskState.EXECUTING)
    assert is_blocked(TaskState.BLOCKED)
    assert not is_blocked(TaskState.EXECUTING)


def test_all_terminal_paths_cover_three_outcomes():
    paths = all_terminal_paths()
    terminal_endings = {p[-1] for p in paths}
    assert TaskState.ARCHIVED in terminal_endings
    assert TaskState.FAILED in terminal_endings
    assert TaskState.CANCELLED in terminal_endings


def test_lease_reclaim_is_self_loop():
    assert (
        apply(TaskState.EXECUTING, TransitionEvent.lease_expired_reclaim)
        == TaskState.EXECUTING
    )
