"""Filesystem-backed pipeline event transport with ack semantics (T-215)."""
from __future__ import annotations

import datetime as _dt
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


_SIG_EXCLUDE = {"signature"}


class PipelineTimeout(Exception):
    """Raised when wait_for_ack does not observe an ack within the deadline."""


def _canonical_json(entry: Dict[str, Any]) -> bytes:
    return json.dumps(
        entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _strip(entry: Dict[str, Any], exclude: set) -> Dict[str, Any]:
    return {k: v for k, v in entry.items() if k not in exclude}


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _gen_event_id() -> str:
    return "PE-" + secrets.token_hex(8)


def _sign_event(entry: Dict[str, Any], signing_agent_id: str) -> str:
    """Sign canonical JSON of (entry minus signature) with agent's ed25519 key."""
    from src.crypto.keys import load_keypair
    from src.crypto.sig import encode_sig, sign

    private_bytes, _pub = load_keypair(signing_agent_id)
    payload = _canonical_json(_strip(entry, _SIG_EXCLUDE))
    raw_sig = sign(payload, private_bytes)
    return encode_sig(raw_sig)


def _validate_schema(entry: Dict[str, Any]) -> None:
    """Validate event against schema/pipeline-event.schema.json. Silent skip if jsonschema unavailable."""
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return
    schema_path = Path("schema/pipeline-event.schema.json")
    if not schema_path.exists():
        return
    schema = json.loads(schema_path.read_text("utf-8"))
    jsonschema.validate(entry, schema)


def _atomic_write_yaml(path: Path, data: Dict[str, Any]) -> None:
    """Write dict to path as YAML via temp+fsync+rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import yaml  # type: ignore

        body = yaml.safe_dump(data, sort_keys=True, default_flow_style=False)
    except ImportError:
        body = json.dumps(data, sort_keys=True, indent=2)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{secrets.token_hex(4)}")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, body.encode("utf-8"))
        try:
            os.fdatasync(fd)
        except (AttributeError, OSError):
            os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))


def _load_yaml(path: Path) -> Dict[str, Any]:
    raw = path.read_text("utf-8")
    try:
        import yaml  # type: ignore

        return yaml.safe_load(raw)
    except ImportError:
        return json.loads(raw)


_ACK_KIND_MAP = {
    "memory_write_request": "memory_write_ack",
    "catalog_regen_request": "catalog_regen_ack",
}


class PipelineTransport:
    """Send pipeline events, await acks, and emit acks for received events."""

    def __init__(
        self,
        pipeline_dir: str = "orchestration/pipeline",
        ack_dir: str = "orchestration/pipeline/.ack",
    ) -> None:
        self.pipeline_dir = Path(pipeline_dir)
        self.ack_dir = Path(ack_dir)
        self.pipeline_dir.mkdir(parents=True, exist_ok=True)
        self.ack_dir.mkdir(parents=True, exist_ok=True)

    def send(
        self,
        from_agent: str,
        to_agent: str,
        kind: str,
        payload: Dict[str, Any],
        signing_agent_id: str,
        ack_timeout_seconds: int = 60,
        correlation_id: Optional[str] = None,
    ) -> str:
        event_id = _gen_event_id()
        event: Dict[str, Any] = {
            "event_id": event_id,
            "from_agent": from_agent,
            "to_agent": to_agent,
            "kind": kind,
            "payload": payload,
            "emitted_at": _utc_now_iso(),
            "ack_timeout_seconds": int(ack_timeout_seconds),
            "correlation_id": correlation_id,
        }
        event["signature"] = _sign_event(event, signing_agent_id)
        _validate_schema(event)
        target = self.pipeline_dir / f"{event_id}.yaml"
        _atomic_write_yaml(target, event)
        return event_id

    def wait_for_ack(
        self,
        event_id: str,
        ack_timeout_seconds: int = 60,
        poll_interval_ms: int = 250,
    ) -> Dict[str, Any]:
        ack_path = self.ack_dir / f"{event_id}.yaml"
        deadline = time.monotonic() + ack_timeout_seconds
        interval = poll_interval_ms / 1000.0
        while True:
            if ack_path.exists():
                return _load_yaml(ack_path)
            if time.monotonic() >= deadline:
                raise PipelineTimeout(
                    f"no ack for {event_id} within {ack_timeout_seconds}s"
                )
            time.sleep(interval)

    def send_and_wait(
        self,
        from_agent: str,
        to_agent: str,
        kind: str,
        payload: Dict[str, Any],
        signing_agent_id: str,
        ack_timeout_seconds: int = 60,
        poll_interval_ms: int = 250,
        correlation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        event_id = self.send(
            from_agent=from_agent,
            to_agent=to_agent,
            kind=kind,
            payload=payload,
            signing_agent_id=signing_agent_id,
            ack_timeout_seconds=ack_timeout_seconds,
            correlation_id=correlation_id,
        )
        return self.wait_for_ack(
            event_id,
            ack_timeout_seconds=ack_timeout_seconds,
            poll_interval_ms=poll_interval_ms,
        )

    def ack(
        self,
        event_id: str,
        ack_kind: Optional[str],
        signing_agent_id: str,
        from_agent: str,
        to_agent: str,
        payload: Optional[Dict[str, Any]] = None,
        correlation_id: Optional[str] = None,
    ) -> str:
        """Write an ack event addressed back to the original sender.

        `from_agent` is the acker's agent_id; `to_agent` is the original sender's agent_id.
        """
        if ack_kind is None:
            raise ValueError("ack_kind required (e.g. 'memory_write_ack')")
        ack_event_id = _gen_event_id()
        ack_payload = dict(payload) if payload else {}
        ack_payload.setdefault("in_response_to", event_id)
        event: Dict[str, Any] = {
            "event_id": ack_event_id,
            "from_agent": from_agent,
            "to_agent": to_agent,
            "kind": ack_kind,
            "payload": ack_payload,
            "emitted_at": _utc_now_iso(),
            "ack_timeout_seconds": 60,
            "correlation_id": correlation_id or event_id,
        }
        event["signature"] = _sign_event(event, signing_agent_id)
        _validate_schema(event)
        target = self.ack_dir / f"{event_id}.yaml"
        _atomic_write_yaml(target, event)
        return ack_event_id


class PipelineReceiver:
    """Poll for pipeline events addressed to a given agent_id and matching kinds."""

    def __init__(
        self,
        pipeline_dir: str = "orchestration/pipeline",
        consumed_subdir: str = ".consumed",
    ) -> None:
        self.pipeline_dir = Path(pipeline_dir)
        self.consumed_dir = self.pipeline_dir / consumed_subdir
        self.pipeline_dir.mkdir(parents=True, exist_ok=True)
        self.consumed_dir.mkdir(parents=True, exist_ok=True)

    def _list_pending(self) -> List[Path]:
        out: List[Path] = []
        for p in self.pipeline_dir.iterdir():
            if not p.is_file():
                continue
            if p.suffix != ".yaml":
                continue
            if p.name.startswith("."):
                continue
            out.append(p)
        out.sort(key=lambda x: (x.stat().st_mtime_ns, x.name))
        return out

    def _matches(self, event: Dict[str, Any], agent_id: str, kinds: List[str]) -> bool:
        if event.get("to_agent") != agent_id:
            return False
        if kinds and event.get("kind") not in kinds:
            return False
        return True

    def _consume(self, path: Path) -> None:
        target = self.consumed_dir / path.name
        try:
            os.replace(str(path), str(target))
        except OSError:
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    def poll(
        self,
        agent_id: str,
        kinds: List[str],
        poll_interval_ms: int = 250,
        max_iterations: Optional[int] = None,
        deadline_seconds: Optional[float] = None,
    ) -> Iterator[Dict[str, Any]]:
        """Yield events addressed to agent_id with kind in kinds.

        Stops when max_iterations is reached (if set) or deadline_seconds elapses (if set).
        Without either bound, blocks forever — caller must consume + break.
        """
        interval = poll_interval_ms / 1000.0
        started = time.monotonic()
        iters = 0
        while True:
            for p in self._list_pending():
                try:
                    event = _load_yaml(p)
                except (OSError, ValueError):
                    continue
                if not isinstance(event, dict):
                    continue
                if self._matches(event, agent_id, kinds):
                    self._consume(p)
                    yield event
            iters += 1
            if max_iterations is not None and iters >= max_iterations:
                return
            if deadline_seconds is not None and (time.monotonic() - started) >= deadline_seconds:
                return
            time.sleep(interval)
