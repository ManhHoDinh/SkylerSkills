"""Unit tests for src.pipeline.transport (T-215)."""
from __future__ import annotations

import re
import sys
import threading
import time
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.crypto.sig import decode_sig, verify  # noqa: E402
from src.pipeline.transport import (  # noqa: E402
    PipelineReceiver,
    PipelineTimeout,
    PipelineTransport,
    _SIG_EXCLUDE,
    _canonical_json,
    _strip,
)

EVENT_ID_RE = re.compile(r"^PE-[a-z0-9]{16}$")


@pytest.fixture
def pipeline_sandbox(tmp_path, monkeypatch):
    """Run tests in tmp_path with schema/ + ops/keys/ scaffolding."""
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
    yield tmp_path


def _register(agent_short: str) -> None:
    keys_mod.register_agent(agent_short)


def test_event_id_format(pipeline_sandbox):
    _register("archivist.alpha")
    t = PipelineTransport()
    eid = t.send(
        from_agent="agent:archivist.alpha",
        to_agent="agent:memory_writer.one",
        kind="memory_write_request",
        payload={"path": "memory/M-2026-0001.md"},
        signing_agent_id="archivist.alpha",
    )
    assert EVENT_ID_RE.match(eid), eid
    assert (Path("orchestration/pipeline") / f"{eid}.yaml").exists()


def test_send_then_ack_roundtrip(pipeline_sandbox):
    _register("archivist.alpha")
    _register("memory_writer.one")
    t_sender = PipelineTransport()
    t_acker = PipelineTransport()
    eid = t_sender.send(
        from_agent="agent:archivist.alpha",
        to_agent="agent:memory_writer.one",
        kind="memory_write_request",
        payload={"path": "memory/M.md"},
        signing_agent_id="archivist.alpha",
    )
    t_acker.ack(
        event_id=eid,
        ack_kind="memory_write_ack",
        signing_agent_id="memory_writer.one",
        from_agent="agent:memory_writer.one",
        to_agent="agent:archivist.alpha",
        payload={"status": "ok"},
    )
    ack_event = t_sender.wait_for_ack(eid, ack_timeout_seconds=2, poll_interval_ms=50)
    assert ack_event["kind"] == "memory_write_ack"
    assert ack_event["payload"]["in_response_to"] == eid
    assert ack_event["payload"]["status"] == "ok"
    assert ack_event["to_agent"] == "agent:archivist.alpha"


def test_wait_for_ack_timeout(pipeline_sandbox):
    _register("archivist.alpha")
    t = PipelineTransport()
    eid = t.send(
        from_agent="agent:archivist.alpha",
        to_agent="agent:memory_writer.one",
        kind="memory_write_request",
        payload={},
        signing_agent_id="archivist.alpha",
    )
    start = time.monotonic()
    with pytest.raises(PipelineTimeout):
        t.wait_for_ack(eid, ack_timeout_seconds=1, poll_interval_ms=50)
    assert time.monotonic() - start >= 1.0


def test_multiple_events_fifo(pipeline_sandbox):
    _register("archivist.alpha")
    _register("memory_writer.one")
    t = PipelineTransport()
    eids = []
    for i in range(3):
        eid = t.send(
            from_agent="agent:archivist.alpha",
            to_agent="agent:memory_writer.one",
            kind="memory_write_request",
            payload={"i": i},
            signing_agent_id="archivist.alpha",
        )
        eids.append(eid)
        time.sleep(0.02)  # ensure distinct mtimes
    rcv = PipelineReceiver()
    received = list(
        rcv.poll(
            "agent:memory_writer.one",
            kinds=["memory_write_request"],
            poll_interval_ms=20,
            max_iterations=1,
        )
    )
    assert [e["payload"]["i"] for e in received] == [0, 1, 2]
    assert [e["event_id"] for e in received] == eids


def test_signature_roundtrip(pipeline_sandbox):
    _register("archivist.alpha")
    _register("memory_writer.one")
    t_sender = PipelineTransport()
    t_acker = PipelineTransport()
    eid = t_sender.send(
        from_agent="agent:archivist.alpha",
        to_agent="agent:memory_writer.one",
        kind="memory_write_request",
        payload={"k": "v"},
        signing_agent_id="archivist.alpha",
    )
    # event file signature verifies under archivist pubkey
    from src.pipeline.transport import _load_yaml

    event = _load_yaml(Path("orchestration/pipeline") / f"{eid}.yaml")
    sig_bytes = decode_sig(event["signature"])
    payload = _canonical_json(_strip(event, _SIG_EXCLUDE))
    archivist_pub = keys_mod.load_public_key("archivist.alpha")
    assert verify(payload, sig_bytes, archivist_pub) is True
    # ack roundtrip
    t_acker.ack(
        event_id=eid,
        ack_kind="memory_write_ack",
        signing_agent_id="memory_writer.one",
        from_agent="agent:memory_writer.one",
        to_agent="agent:archivist.alpha",
        payload={"ok": True},
    )
    ack_event = _load_yaml(Path("orchestration/pipeline/.ack") / f"{eid}.yaml")
    ack_sig = decode_sig(ack_event["signature"])
    ack_payload = _canonical_json(_strip(ack_event, _SIG_EXCLUDE))
    mw_pub = keys_mod.load_public_key("memory_writer.one")
    assert verify(ack_payload, ack_sig, mw_pub) is True


def test_receiver_filters_by_to_agent_and_kind(pipeline_sandbox):
    _register("archivist.alpha")
    t = PipelineTransport()
    t.send(
        from_agent="agent:archivist.alpha",
        to_agent="agent:memory_writer.one",
        kind="memory_write_request",
        payload={"target": "mw"},
        signing_agent_id="archivist.alpha",
    )
    t.send(
        from_agent="agent:archivist.alpha",
        to_agent="agent:catalog_builder.one",
        kind="catalog_regen_request",
        payload={"target": "cb"},
        signing_agent_id="archivist.alpha",
    )
    rcv = PipelineReceiver()
    mw_events = list(
        rcv.poll(
            "agent:memory_writer.one",
            kinds=["memory_write_request"],
            poll_interval_ms=20,
            max_iterations=1,
        )
    )
    assert len(mw_events) == 1
    assert mw_events[0]["payload"]["target"] == "mw"


def test_send_and_wait_helper(pipeline_sandbox):
    _register("archivist.alpha")
    _register("memory_writer.one")
    t_sender = PipelineTransport()
    t_acker = PipelineTransport()

    def acker():
        rcv = PipelineReceiver()
        for event in rcv.poll(
            "agent:memory_writer.one",
            kinds=["memory_write_request"],
            poll_interval_ms=50,
            deadline_seconds=3.0,
        ):
            t_acker.ack(
                event_id=event["event_id"],
                ack_kind="memory_write_ack",
                signing_agent_id="memory_writer.one",
                from_agent="agent:memory_writer.one",
                to_agent="agent:archivist.alpha",
                payload={"observed": event["payload"].get("x")},
            )
            return

    th = threading.Thread(target=acker, daemon=True)
    th.start()
    ack_event = t_sender.send_and_wait(
        from_agent="agent:archivist.alpha",
        to_agent="agent:memory_writer.one",
        kind="memory_write_request",
        payload={"x": 42},
        signing_agent_id="archivist.alpha",
        ack_timeout_seconds=3,
        poll_interval_ms=50,
    )
    th.join(timeout=3.0)
    assert ack_event["kind"] == "memory_write_ack"
    assert ack_event["payload"]["observed"] == 42
