"""ExecutorAgent stub (T-209). Iterates plan steps with claim+lease+fsm."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.agents.base import BaseAgent
from src.locks import fs_lock
from src.state_machine import fsm as sm_fsm


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))


class ExecutorAgent(BaseAgent):
    role = "executor"

    def __init__(
        self,
        agent_id: str = "executor.main",
        role: str = "executor",
        model_version: str = "claude-opus-4-7",
        artifacts_root: str = "artifacts",
        **kw: Any,
    ):
        super().__init__(agent_id=agent_id, role=role, model_version=model_version, **kw)
        self.artifacts_root = Path(artifacts_root)

    def run(
        self,
        plan: Dict[str, Any],
        lease_ttl_seconds: int = 60,
        acquire_lock: bool = True,
    ) -> Dict[str, Any]:
        """Iterate plan steps; write placeholder artifacts; advance fsm transitions."""
        task_id = plan["task_id"]
        steps: List[Dict[str, Any]] = list(plan.get("steps") or [])
        results: List[Dict[str, Any]] = []
        current_state = sm_fsm.TaskState.APPROVED

        full_id = f"agent:{self.role}.{self.agent_id}"
        lock = None
        if acquire_lock:
            result = fs_lock.acquire(
                task_id=task_id,
                agent_id=full_id,
                lease_ttl_seconds=lease_ttl_seconds,
                signing_agent_id=self.agent_id,
            )
            if isinstance(result, fs_lock.NotAcquired):
                raise RuntimeError(f"could not acquire lock for {task_id}: {result}")
            lock = result

        try:
            current_state = sm_fsm.apply(
                current_state, sm_fsm.TransitionEvent.executor_claimed
            )
            for step in steps:
                step_id = step["step_id"]
                self.emit_step_start(
                    task_id=task_id,
                    step_id=step_id,
                    from_state="APPROVED",
                    to_state="EXECUTING",
                    on="executor_claimed",
                )
                artifact = self._write_placeholder_artifact(task_id, step_id, step)
                results.append({"step_id": step_id, "artifact": str(artifact)})
                self.emit_step_end(
                    task_id=task_id,
                    step_id=step_id,
                    from_state="EXECUTING",
                    to_state="VALIDATING",
                    on="execution_complete",
                )
            current_state = sm_fsm.apply(
                current_state, sm_fsm.TransitionEvent.execution_complete
            )
        finally:
            if lock is not None:
                fs_lock.release(task_id=task_id, agent_id=full_id)

        return {
            "task_id": task_id,
            "final_state": current_state.value,
            "step_results": results,
            "agent": f"agent:{self.role}.{self.agent_id}",
            "completed_at": _utc_now_iso(),
        }

    def _write_placeholder_artifact(
        self,
        task_id: str,
        step_id: str,
        step: Dict[str, Any],
    ) -> Path:
        rel_dir = self.artifacts_root / task_id / step_id
        rel_path = rel_dir / "placeholder.txt"
        self.require_permission(str(rel_path.as_posix()), "write")
        body = json.dumps(
            {
                "task_id": task_id,
                "step_id": step_id,
                "action": step.get("action", ""),
                "produced_by": f"agent:{self.role}.{self.agent_id}",
                "produced_at": _utc_now_iso(),
                "marker": "executor-placeholder-v1",
            },
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
        _atomic_write_bytes(rel_path, body)
        return rel_path


__all__ = ["ExecutorAgent"]
