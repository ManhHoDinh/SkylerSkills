"""ArchivistAgent stub (T-211). Writes tasks/done/<task_id>/summary.yaml + sends pipeline events."""
from __future__ import annotations

import datetime as _dt
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from src.agents.base import BaseAgent
from src.pipeline.transport import PipelineTransport


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _atomic_write_yaml(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    body = yaml.safe_dump(data, sort_keys=True, default_flow_style=False)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, body.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))


class ArchivistAgent(BaseAgent):
    role = "archivist"

    def __init__(
        self,
        agent_id: str = "archivist.main",
        role: str = "archivist",
        model_version: str = "claude-opus-4-7",
        tasks_done_root: str = "tasks/done",
        transport: Optional[PipelineTransport] = None,
        **kw: Any,
    ):
        super().__init__(agent_id=agent_id, role=role, model_version=model_version, **kw)
        self.tasks_done_root = Path(tasks_done_root)
        self.transport = transport or PipelineTransport()

    def run(
        self,
        task_id: str,
        plan_id: str,
        outcome: str = "success",
        artifacts: Optional[List[Dict[str, Any]]] = None,
        memory_updates: Optional[List[Dict[str, Any]]] = None,
        send_events: bool = True,
    ) -> Dict[str, Any]:
        """Write summary.yaml then send memory_write_request + catalog_regen_request."""
        summary_path = self.tasks_done_root / task_id / "summary.yaml"
        self.require_permission(str(summary_path.as_posix()), "write")

        body: Dict[str, Any] = {
            "task_id": task_id,
            "plan_id": plan_id,
            "outcome": outcome,
            "artifacts": artifacts or [],
            "memory_updates": memory_updates or [],
            "archived_by": f"agent:{self.role}.{self.agent_id}",
            "archived_at": _utc_now_iso(),
        }
        _atomic_write_yaml(summary_path, body)

        event_ids: Dict[str, str] = {}
        if send_events:
            from_agent = f"agent:{self.role}.{self.agent_id}"
            mw_payload = {
                "task_id": task_id,
                "plan_id": plan_id,
                "memory_updates": memory_updates or [],
                "summary_path": str(summary_path.as_posix()),
            }
            event_ids["memory_write_request"] = self.transport.send(
                from_agent=from_agent,
                to_agent="agent:memory_writer.main",
                kind="memory_write_request",
                payload=mw_payload,
                signing_agent_id=self.agent_id,
            )
            cb_payload = {
                "task_id": task_id,
                "trigger": "archive_complete",
                "summary_path": str(summary_path.as_posix()),
            }
            event_ids["catalog_regen_request"] = self.transport.send(
                from_agent=from_agent,
                to_agent="agent:catalog_builder.main",
                kind="catalog_regen_request",
                payload=cb_payload,
                signing_agent_id=self.agent_id,
            )

        return {
            "task_id": task_id,
            "summary_path": str(summary_path.as_posix()),
            "events_sent": event_ids,
            "archived_at": body["archived_at"],
        }


__all__ = ["ArchivistAgent"]
