"""OrchestratorAgent stub (T-214). Reads orchestration/routing.yaml, routes a
task to an agent_role via match rules, tracks per-role parallelism budgets.
Uses src.locks.selector for backend choice.
"""
from __future__ import annotations

import fnmatch
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import jsonschema

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore

from src.agents.base import BaseAgent
from src.locks.selector import select_backend

ROUTING_SCHEMA_PATH = Path("schema/routing.schema.json")
DEFAULT_ROUTING_PATH = Path("orchestration/routing.yaml")


def _load_yaml(path: Path) -> Dict[str, Any]:
    raw = path.read_text("utf-8")
    if yaml is not None:
        data = yaml.safe_load(raw) or {}
    else:
        data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"routing.yaml must be a mapping, got {type(data).__name__}")
    return data


@dataclass
class _RouteMatcher:
    rule: Dict[str, Any]

    def matches(self, task: Dict[str, Any]) -> bool:
        m = self.rule.get("match", {}) or {}
        skill_ref = task.get("skill_ref")
        tags = set(task.get("tags", []) or [])
        if "skill_ref" in m:
            pat = m["skill_ref"]
            if skill_ref is None:
                return False
            if "*" in pat:
                if not fnmatch.fnmatchcase(skill_ref, pat):
                    return False
            elif skill_ref != pat:
                return False
        if m.get("tags_any"):
            if not (set(m["tags_any"]) & tags):
                return False
        if m.get("tags_all"):
            if not set(m["tags_all"]).issubset(tags):
                return False
        if m.get("model_hint") and task.get("model_hint") != m["model_hint"]:
            return False
        if "parallel_safe" in m and m["parallel_safe"] is not None:
            if task.get("parallel_safe") != m["parallel_safe"]:
                return False
        return True


class OrchestratorAgent(BaseAgent):
    role = "orchestrator"

    def __init__(
        self,
        agent_id: str = "main",
        model_version: str = "claude-opus-4-7",
        routing_path: Path = DEFAULT_ROUTING_PATH,
        agent_count: int = 8,
    ) -> None:
        super().__init__(agent_id=agent_id, role="orchestrator", model_version=model_version)
        self.routing_path = Path(routing_path)
        self.agent_count = agent_count
        self._routing: Optional[Dict[str, Any]] = None
        self._inflight: Counter = Counter()

    def load_routing(self) -> Dict[str, Any]:
        data = _load_yaml(self.routing_path)
        schema = json.loads(ROUTING_SCHEMA_PATH.read_text("utf-8"))
        jsonschema.validate(data, schema)
        self._routing = data
        return data

    def lock_backend(self):
        return select_backend(self.agent_count)

    def route(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Return the target route for task. Falls back to default_route on no match."""
        routing = self._routing or self.load_routing()
        matched: List[Dict[str, Any]] = []
        for rule in routing.get("routes", []) or []:
            if _RouteMatcher(rule).matches(task):
                matched.append(rule)
        if not matched:
            return dict(routing["default_route"])
        # Highest priority value wins (per routing schema).
        matched.sort(key=lambda r: -r["priority"])
        return dict(matched[0]["target"])

    def can_dispatch(self, target: Dict[str, Any]) -> bool:
        cap = target.get("max_concurrency")
        if cap is None:
            return True
        return self._inflight[target.get("agent_role", "")] < cap

    def acquire_slot(self, target: Dict[str, Any]) -> bool:
        if not self.can_dispatch(target):
            return False
        self._inflight[target.get("agent_role", "")] += 1
        return True

    def release_slot(self, target: Dict[str, Any]) -> None:
        role = target.get("agent_role", "")
        if self._inflight[role] > 0:
            self._inflight[role] -= 1

    def run(self, task: Dict[str, Any]) -> Dict[str, Any]:
        target = self.route(task)
        return {
            "task_id": task.get("task_id"),
            "target": target,
            "inflight": dict(self._inflight),
        }


__all__ = ["OrchestratorAgent"]
