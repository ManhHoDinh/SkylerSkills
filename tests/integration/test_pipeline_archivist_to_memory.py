"""Integration test: archivist -> memory_writer pipeline handshake (T-215)."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.pipeline.transport import (  # noqa: E402
    PipelineReceiver,
    PipelineTransport,
)


@pytest.fixture
def pipeline_sandbox(tmp_path, monkeypatch):
    real_schema = _ROOT / "schema"
    if real_schema.exists():
        target = tmp_path / "schema"
        target.mkdir(parents=True, exist_ok=True)
        for f in real_schema.iterdir():
            if f.is_file():
                (target / f.name).write_bytes(f.read_bytes())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(keys_mod, "KEYS_DIR", Path("ops/keys"))
    Path("ops/keys").mkdir(parents=True, exist_ok=True)
    Path("orchestration/pipeline/.ack").mkdir(parents=True, exist_ok=True)
    keys_mod.register_agent("archivist.alpha")
    keys_mod.register_agent("memory_writer.one")
    yield tmp_path


def test_archivist_to_memory_writer_handshake(pipeline_sandbox):
    """Two threads: archivist sends memory_write_request, memory_writer acks."""
    ack_result: dict = {}
    received_event: dict = {}
    errors: list = []

    def archivist():
        try:
            sender = PipelineTransport()
            ack = sender.send_and_wait(
                from_agent="agent:archivist.alpha",
                to_agent="agent:memory_writer.one",
                kind="memory_write_request",
                payload={
                    "memory_path": "memory/M-2026-0042.md",
                    "checksum": "sha256:" + "a" * 64,
                },
                signing_agent_id="archivist.alpha",
                ack_timeout_seconds=5,
                poll_interval_ms=50,
            )
            ack_result.update(ack)
        except Exception as e:  # pragma: no cover - captured for assertion
            errors.append(("archivist", repr(e)))

    def memory_writer():
        try:
            rcv = PipelineReceiver()
            acker = PipelineTransport()
            for event in rcv.poll(
                "agent:memory_writer.one",
                kinds=["memory_write_request"],
                poll_interval_ms=50,
                deadline_seconds=5.0,
            ):
                received_event.update(event)
                acker.ack(
                    event_id=event["event_id"],
                    ack_kind="memory_write_ack",
                    signing_agent_id="memory_writer.one",
                    from_agent="agent:memory_writer.one",
                    to_agent="agent:archivist.alpha",
                    payload={"applied": True, "memory_path": event["payload"]["memory_path"]},
                )
                return
        except Exception as e:  # pragma: no cover - captured for assertion
            errors.append(("memory_writer", repr(e)))

    t_mw = threading.Thread(target=memory_writer, daemon=True)
    t_arc = threading.Thread(target=archivist, daemon=True)
    t_mw.start()
    t_arc.start()
    t_arc.join(timeout=6.0)
    t_mw.join(timeout=6.0)

    assert not errors, errors
    assert received_event.get("kind") == "memory_write_request"
    assert received_event["payload"]["memory_path"] == "memory/M-2026-0042.md"
    assert ack_result.get("kind") == "memory_write_ack"
    assert ack_result["payload"]["applied"] is True
    assert ack_result["payload"]["memory_path"] == "memory/M-2026-0042.md"
    assert ack_result["from_agent"] == "agent:memory_writer.one"
    assert ack_result["to_agent"] == "agent:archivist.alpha"
    assert ack_result["payload"]["in_response_to"] == received_event["event_id"]
