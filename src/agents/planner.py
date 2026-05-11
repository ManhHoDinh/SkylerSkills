"""PlannerAgent stub (T-207). Emits a schema-valid plan_dict."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import jsonschema

from src.agents.base import BaseAgent

SCHEMA_PATH = Path("schema/plan.schema.json")


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _stable_int(seed: str, modulo: int) -> int:
    return int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16) % modulo


def _derive_plan_id(task_id: str) -> str:
    # task_id pattern TASK-YYYY-NNNN
    m = re.match(r"^TASK-(\d{4})-(\d{4,})$", task_id)
    if not m:
        year = _dt.datetime.now(_dt.timezone.utc).strftime("%Y")
        n = _stable_int(task_id, 9999) + 1
        return f"PLAN-{year}-{n:04d}"
    return f"PLAN-{m.group(1)}-{m.group(2)}"


class PlannerAgent(BaseAgent):
    role = "planner"

    def __init__(self, agent_id: str = "planner.main", role: str = "planner", model_version: str = "claude-opus-4-7", **kw: Any):
        super().__init__(agent_id=agent_id, role=role, model_version=model_version, **kw)

    def run(self, request_dict: Dict[str, Any]) -> Dict[str, Any]:
        """Build and return a schema-valid plan dict for the given request.

        request_dict is loosely typed: we expect at minimum task_id (or we
        derive one), and optionally summary / in_scope / out_of_scope.
        """
        task_id = request_dict.get("task_id") or self._derive_task_id(request_dict)
        plan_id = _derive_plan_id(task_id)
        summary = request_dict.get("summary") or request_dict.get("title") or "Auto-generated plan"
        in_scope: List[str] = list(request_dict.get("in_scope") or [summary])
        out_of_scope: List[str] = list(request_dict.get("out_of_scope") or ["non-essential refactors"])
        skill_ref = request_dict.get("skill_ref") or "GENERIC_TASK@1.0.0"

        plan: Dict[str, Any] = {
            "plan_id": plan_id,
            "task_id": task_id,
            "version": "1.0.0",
            "status": "draft",
            "ralplan_dr": {
                "principles": [
                    "Make the minimal change that satisfies acceptance criteria.",
                    "Verify before claiming completion.",
                    "Prefer reversible operations and small steps.",
                ],
                "decision_drivers": [
                    "Schema validity",
                    "Deterministic replay",
                    "Bounded blast radius",
                ],
                "options": [
                    {
                        "id": "OPT-001",
                        "name": "Direct implementation",
                        "pros": ["fast", "low coordination overhead"],
                        "cons": ["less review surface"],
                        "invalidation_rationale_if_rejected": None,
                    },
                    {
                        "id": "OPT-002",
                        "name": "Staged implementation",
                        "pros": ["reviewable steps"],
                        "cons": ["slower"],
                        "invalidation_rationale_if_rejected": "rejected: speed-critical",
                    },
                ],
            },
            "assumptions": list(request_dict.get("assumptions") or []),
            "clarifications_needed": list(request_dict.get("clarifications_needed") or []),
            "requirements": {
                "summary": summary,
                "in_scope": in_scope,
                "out_of_scope": out_of_scope,
            },
            "acceptance_criteria": [
                {
                    "id": "AC-001",
                    "statement": "Output validates against declared schemas.",
                    "testable": True,
                    "verify": "Run validators on emitted artifacts.",
                }
            ],
            "steps": [
                {
                    "step_id": "STEP-001",
                    "action": "Implement scope per acceptance criteria.",
                    "skill_ref": skill_ref,
                    "inputs": [],
                    "outputs": [],
                    "depends_on": [],
                    "validators": ["schema"],
                    "completion_criteria": ["artifacts produced"],
                    "failure_states": ["schema_invalid"],
                    "estimated_minutes": 30,
                    "parallel_safe": True,
                }
            ],
            "dependency_graph": {
                "nodes": ["STEP-001"],
                "edges": [],
            },
            "risks": [
                {
                    "id": "R-001",
                    "scenario": "Ambiguous requirements lead to wrong output.",
                    "likelihood": "medium",
                    "impact": "medium",
                    "mitigation": "Clarifications round before execution.",
                    "owner": f"agent:{self.role}.{self.agent_id}",
                },
                {
                    "id": "R-002",
                    "scenario": "Schema drift breaks artifact validation.",
                    "likelihood": "low",
                    "impact": "high",
                    "mitigation": "Pin schema versions; validate in CI.",
                    "owner": f"agent:{self.role}.{self.agent_id}",
                },
                {
                    "id": "R-003",
                    "scenario": "Step output not deterministic for replay.",
                    "likelihood": "low",
                    "impact": "medium",
                    "mitigation": "Pin seeds and model_version.",
                    "owner": f"agent:{self.role}.{self.agent_id}",
                },
            ],
            "verification": [
                {
                    "id": "VER-001",
                    "method": "schema",
                    "evidence_required": "jsonschema validation report",
                },
                {
                    "id": "VER-002",
                    "method": "unit",
                    "evidence_required": "pytest exit code 0",
                },
            ],
            "adr": {
                "decision": "Adopt minimal in-scope implementation path.",
                "drivers": [
                    "Time pressure",
                    "Reversibility",
                ],
                "alternatives": [
                    {"name": "Staged rollout", "rejected_because": "Out of scope for this iteration."},
                ],
                "why_chosen": "Smallest blast radius matching acceptance criteria.",
                "consequences": ["Possible follow-up tasks for hardening."],
                "follow_ups": ["Add observability after baseline lands."],
            },
        }

        self._validate(plan)
        return plan

    def _derive_task_id(self, request_dict: Dict[str, Any]) -> str:
        rid = request_dict.get("request_id") or ""
        m = re.match(r"^REQ-(\d{4})-(\d{4,})$", rid)
        if m:
            return f"TASK-{m.group(1)}-{m.group(2)}"
        year = _dt.datetime.now(_dt.timezone.utc).strftime("%Y")
        n = _stable_int(rid or json.dumps(request_dict, sort_keys=True, default=str), 9999) + 1
        return f"TASK-{year}-{n:04d}"

    @staticmethod
    def _validate(plan: Dict[str, Any]) -> None:
        schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
        jsonschema.validate(plan, schema)


__all__ = ["PlannerAgent"]
