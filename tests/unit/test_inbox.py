"""Unit tests for src.inbox.auth (T-314)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.inbox.auth import (  # noqa: E402
    SchemaInvalid,
    SignatureInvalid,
    load_request,
    sign_request,
    submit_request,
    validate_request,
    verify_request_signature,
)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    real_schema = _ROOT / "schema"
    if real_schema.exists():
        dst = tmp_path / "schema"
        dst.mkdir(parents=True, exist_ok=True)
        for f in real_schema.iterdir():
            if f.is_file():
                (dst / f.name).write_bytes(f.read_bytes())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(keys_mod, "KEYS_DIR", Path("ops/keys"))
    Path("ops/keys").mkdir(parents=True, exist_ok=True)
    yield tmp_path


def _make_request(submitted_by: str = "agent:user.alice", **kw):
    body = {
        "request_id": kw.get("request_id", "REQ-2026-0042"),
        "submitted_by": submitted_by,
        "submitted_at": "2026-05-11T01:02:03.000000Z",
        "summary": "stub",
        "priority": kw.get("priority", "normal"),
    }
    for k in ("tags", "context", "deadline"):
        if k in kw:
            body[k] = kw[k]
    return body


def test_validate_accepts_minimal_valid_request(sandbox):
    body = _make_request()
    validate_request(body)


def test_validate_rejects_missing_required_field(sandbox):
    body = _make_request()
    del body["summary"]
    with pytest.raises(SchemaInvalid):
        validate_request(body)


def test_validate_rejects_bad_request_id_format(sandbox):
    body = _make_request(request_id="not-a-req-id")
    with pytest.raises(SchemaInvalid):
        validate_request(body)


def test_sign_and_verify_roundtrip(sandbox):
    keys_mod.register_agent("user.alice")
    body = _make_request()
    sign_request(body, "user.alice")
    assert body["signature"].startswith("ed25519:")
    assert verify_request_signature(body) is True


def test_verify_fails_on_missing_signature(sandbox):
    body = _make_request()
    with pytest.raises(SignatureInvalid):
        verify_request_signature(body)


def test_verify_fails_on_user_role_submitter(sandbox):
    body = _make_request(submitted_by="user:alice")
    body["signature"] = "ed25519:AAAA"
    with pytest.raises(SignatureInvalid):
        verify_request_signature(body)


def test_verify_fails_on_tampered_payload(sandbox):
    keys_mod.register_agent("user.alice")
    body = _make_request()
    sign_request(body, "user.alice")
    body["summary"] = "tampered"
    with pytest.raises(SignatureInvalid):
        verify_request_signature(body)


def test_submit_writes_atomic_inbox_entry(sandbox):
    keys_mod.register_agent("user.alice")
    body = _make_request()
    sign_request(body, "user.alice")
    p = Path("req.yaml")
    p.write_text(yaml.safe_dump(body, sort_keys=True), encoding="utf-8")
    dest = submit_request(p, inbox_dir=Path("tasks/inbox"))
    assert dest.exists()
    assert dest.name == "REQ-2026-0042.yaml"
    on_disk = yaml.safe_load(dest.read_text("utf-8"))
    assert on_disk["signature"] == body["signature"]


def test_load_request_normalises_datetime_iso(sandbox):
    """YAML parses bare timestamps into datetime; loader must stringify."""
    raw = (
        "request_id: REQ-2026-0042\n"
        "submitted_by: agent:user.alice\n"
        "submitted_at: 2026-05-11T01:02:03Z\n"
        "summary: ok\n"
    )
    Path("req.yaml").write_text(raw, encoding="utf-8")
    body = load_request(Path("req.yaml"))
    assert isinstance(body["submitted_at"], str)
    validate_request(body)


def test_submit_rejects_bad_signature(sandbox):
    keys_mod.register_agent("user.alice")
    body = _make_request()
    body["signature"] = "ed25519:" + ("A" * 88)
    p = Path("req.yaml")
    p.write_text(yaml.safe_dump(body, sort_keys=True), encoding="utf-8")
    with pytest.raises(SignatureInvalid):
        submit_request(p, inbox_dir=Path("tasks/inbox"))
