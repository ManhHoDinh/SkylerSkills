"""ReviewerAgent stub (T-208). Emits schema-valid review with self_approval_rule."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import jsonschema

from src.agents.base import BaseAgent

SCHEMA_PATH = Path("schema/review.schema.json")


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


class SelfApprovalDenied(Exception):
    """Raised when reviewer matches an actor in plan.history or prior_reviews authors."""


class ReviewerAgent(BaseAgent):
    role = "reviewer"

    def __init__(self, agent_id: str = "reviewer.main", role: str = "reviewer", model_version: str = "claude-opus-4-7", **kw: Any):
        super().__init__(agent_id=agent_id, role=role, model_version=model_version, **kw)

    def run(
        self,
        plan_or_manifest: Dict[str, Any],
        target_type: str = "plan",
        prior_reviews: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Return a schema-valid review dict.

        Enforces self_approval_rule (N-2): reject if reviewer agent_id appears
        as actor in plan.history or as author of any prior_review for this target.
        """
        prior_reviews = prior_reviews or []
        self._enforce_self_approval(plan_or_manifest, prior_reviews)

        target_id = (
            plan_or_manifest.get("plan_id")
            or plan_or_manifest.get("task_id")
            or plan_or_manifest.get("manifest_id")
            or "UNKNOWN-TARGET"
        )
        review_id = self._derive_review_id(target_id)
        revision = 1 + sum(
            1 for r in prior_reviews if (r.get("target_id") == target_id)
        )

        issues = self._collect_issues(plan_or_manifest, target_type)
        score, state = self._score(issues)

        review: Dict[str, Any] = {
            "review_id": review_id,
            "target_id": target_id,
            "target_type": target_type,
            "revision": revision,
            "score": score,
            "state": state,
            "reviewer": f"agent:{self.role}.{self.agent_id}",
            "at": _utc_now_iso(),
            "issues": issues,
        }
        self._validate(review)
        return review

    # ---------- self-approval rule ----------

    def _self_id(self) -> str:
        return f"agent:{self.role}.{self.agent_id}"

    def _enforce_self_approval(
        self,
        plan_or_manifest: Dict[str, Any],
        prior_reviews: List[Dict[str, Any]],
    ) -> None:
        me = self._self_id()
        history = plan_or_manifest.get("history") or []
        for entry in history:
            actor = entry.get("actor") if isinstance(entry, dict) else None
            if actor and actor == me:
                raise SelfApprovalDenied(
                    f"reviewer {me} appears in plan.history; cannot self-approve"
                )
        for pr in prior_reviews:
            author = pr.get("reviewer") if isinstance(pr, dict) else None
            if author and author == me:
                raise SelfApprovalDenied(
                    f"reviewer {me} authored prior review {pr.get('review_id')}; cannot self-approve"
                )

    # ---------- issue collection / scoring ----------

    def _collect_issues(self, target: Dict[str, Any], target_type: str) -> List[Dict[str, Any]]:
        issues: List[Dict[str, Any]] = []
        if target_type == "plan":
            steps = target.get("steps") or []
            if not steps:
                issues.append(
                    {
                        "id": "I-001",
                        "severity": "high",
                        "category": "coverage",
                        "location": "plan.steps",
                        "message": "Plan has no steps.",
                        "suggested_fix": "Add at least one step.",
                    }
                )
            risks = target.get("risks") or []
            if len(risks) < 3:
                issues.append(
                    {
                        "id": "I-002",
                        "severity": "medium",
                        "category": "hidden_risk",
                        "location": "plan.risks",
                        "message": "Fewer than 3 risks documented.",
                        "suggested_fix": "Document at least 3 risks per schema.",
                    }
                )
        return issues

    @staticmethod
    def _score(issues: List[Dict[str, Any]]) -> tuple[int, str]:
        if not issues:
            return 95, "APPROVED"
        severities = [i.get("severity") for i in issues]
        if "critical" in severities:
            return 20, "REJECT"
        if "high" in severities:
            return 55, "REVISE"
        return 75, "REVISE"

    @staticmethod
    def _derive_review_id(target_id: str) -> str:
        h = hashlib.sha256(target_id.encode("utf-8")).hexdigest()[:8]
        year = _dt.datetime.now(_dt.timezone.utc).strftime("%Y")
        return f"REV-{year}-{h}"

    @staticmethod
    def _validate(review: Dict[str, Any]) -> None:
        schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
        jsonschema.validate(review, schema)


__all__ = ["ReviewerAgent", "SelfApprovalDenied"]
