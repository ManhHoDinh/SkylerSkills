"""Unit tests for crypto + state-transition writer + verify-chain."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# Repo root on sys.path.
_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.crypto import rotation as rot_mod  # noqa: E402
from src.crypto.sig import (  # noqa: E402
    decode_sig,
    encode_sig,
    generate_keypair,
    sign,
    verify,
)
from src.state_machine import writer as writer_mod  # noqa: E402
from src.state_machine.writer import (  # noqa: E402
    GENESIS_PREV_HASH,
    _SIG_EXCLUDE,
    _strip,
    append_transition,
    canonical_json,
    compute_entry_hash,
)


# ---------- fixtures: redirect KEYS_DIR + cwd ----------


@pytest.fixture
def repo_sandbox(tmp_path, monkeypatch):
    """Run with cwd=tmp_path; keys + state under tmp_path/ops/keys etc.
    Copies schema dir from real repo so schema validation can run."""
    # copy schema
    real_schema = _ROOT / "schema"
    if real_schema.exists():
        target = tmp_path / "schema"
        target.mkdir(parents=True, exist_ok=True)
        for f in real_schema.iterdir():
            if f.is_file():
                (target / f.name).write_bytes(f.read_bytes())

    monkeypatch.chdir(tmp_path)
    # patch KEYS_DIR + ARCHIVE_DIR in the modules to tmp_path-rooted paths
    new_keys_dir = Path("ops/keys")
    new_archive = new_keys_dir / "_archive"
    monkeypatch.setattr(keys_mod, "KEYS_DIR", new_keys_dir)
    monkeypatch.setattr(rot_mod, "KEYS_DIR", new_keys_dir)
    monkeypatch.setattr(rot_mod, "ARCHIVE_DIR", new_archive)
    new_keys_dir.mkdir(parents=True, exist_ok=True)
    yield tmp_path


# ---------- sig.py ----------


def test_sign_verify_roundtrip():
    priv, pub = generate_keypair()
    msg = b"hello world"
    sig = sign(msg, priv)
    assert verify(msg, sig, pub) is True
    assert verify(b"tampered", sig, pub) is False


def test_sign_verify_wrong_key():
    priv1, _ = generate_keypair()
    _, pub2 = generate_keypair()
    sig = sign(b"abc", priv1)
    assert verify(b"abc", sig, pub2) is False


def test_encode_decode_sig_roundtrip():
    priv, _ = generate_keypair()
    sig = sign(b"x", priv)
    enc = encode_sig(sig)
    assert enc.startswith("ed25519:")
    assert decode_sig(enc) == sig


def test_decode_sig_bad_prefix():
    with pytest.raises(ValueError):
        decode_sig("rsa:abcd")


# ---------- keys.py ----------


def test_register_and_load_agent(repo_sandbox):
    priv, pub = keys_mod.register_agent("executor.alpha")
    p_priv, p_pub = keys_mod.load_keypair("executor.alpha")
    assert p_priv == priv
    assert p_pub == pub
    # mode 600
    mode = os.stat("ops/keys/executor.alpha.priv").st_mode & 0o777
    assert mode == 0o600
    assert keys_mod.load_public_key("executor.alpha") == pub
    assert "executor.alpha" in keys_mod.list_known_agents()


def test_register_existing_raises(repo_sandbox):
    keys_mod.register_agent("planner.one")
    with pytest.raises(FileExistsError):
        keys_mod.register_agent("planner.one")


# ---------- writer.py ----------


def test_canonical_json_sorted_compact():
    out = canonical_json({"b": 2, "a": 1})
    assert out == b'{"a":1,"b":2}'


def test_compute_entry_hash_excludes_hash_and_sig():
    base = {"a": 1, "b": 2}
    h1 = compute_entry_hash(base)
    h2 = compute_entry_hash({**base, "entry_hash": "sha256:zzz", "signature": "ed25519:zzz"})
    assert h1 == h2
    assert h1.startswith("sha256:")


def test_append_transition_genesis(repo_sandbox):
    keys_mod.register_agent("planner.one")
    entry = append_transition(
        task_id="TASK-2026-0001",
        from_state=None,
        to_state="PLANNING",
        on="planner_claimed",
        actor="agent:planner.one",
        evidence={},
        notes=None,
        signing_agent_id="planner.one",
    )
    assert entry["prev_hash"] == GENESIS_PREV_HASH
    assert entry["entry_hash"].startswith("sha256:")
    assert entry["signature"].startswith("ed25519:")
    log = Path("state/tasks.state.jsonl")
    assert log.exists()
    lines = log.read_text("utf-8").strip().split("\n")
    assert len(lines) == 1
    assert json.loads(lines[0]) == entry


def test_append_two_transitions_chain(repo_sandbox):
    keys_mod.register_agent("planner.one")
    keys_mod.register_agent("executor.alpha")
    e1 = append_transition(
        task_id="TASK-2026-0001",
        from_state=None,
        to_state="PLANNING",
        on="planner_claimed",
        actor="agent:planner.one",
        evidence={},
        notes=None,
        signing_agent_id="planner.one",
    )
    e2 = append_transition(
        task_id="TASK-2026-0001",
        from_state="PLANNING",
        to_state="PLAN_REVIEW",
        on="plan_emitted",
        actor="agent:planner.one",
        evidence={},
        notes=None,
        signing_agent_id="planner.one",
    )
    assert e2["prev_hash"] == e1["entry_hash"]
    log = Path("state/tasks.state.jsonl")
    lines = log.read_text("utf-8").strip().split("\n")
    assert len(lines) == 2


def test_append_signature_verifies(repo_sandbox):
    keys_mod.register_agent("planner.one")
    e = append_transition(
        task_id="TASK-2026-0001",
        from_state=None,
        to_state="PLANNING",
        on="planner_claimed",
        actor="agent:planner.one",
        evidence={},
        notes=None,
        signing_agent_id="planner.one",
    )
    pub = keys_mod.load_public_key("planner.one")
    payload = canonical_json(_strip(e, _SIG_EXCLUDE))
    sig = decode_sig(e["signature"])
    assert verify(payload, sig, pub) is True


# ---------- verify-chain tool ----------


def _build_three_entry_log(repo_sandbox):
    keys_mod.register_agent("planner.one")
    keys_mod.register_agent("executor.alpha")
    append_transition(
        task_id="TASK-2026-0001",
        from_state=None,
        to_state="PLANNING",
        on="planner_claimed",
        actor="agent:planner.one",
        evidence={},
        notes=None,
        signing_agent_id="planner.one",
    )
    append_transition(
        task_id="TASK-2026-0001",
        from_state="PLANNING",
        to_state="PLAN_REVIEW",
        on="plan_emitted",
        actor="agent:planner.one",
        evidence={},
        notes=None,
        signing_agent_id="planner.one",
    )
    append_transition(
        task_id="TASK-2026-0001",
        from_state="PLAN_REVIEW",
        to_state="APPROVED",
        on="plan_approved",
        actor="agent:executor.alpha",
        evidence={},
        notes=None,
        signing_agent_id="executor.alpha",
    )


def _run_verify(cwd: Path, log_rel: str = "state/tasks.state.jsonl"):
    tool = _ROOT / "tools" / "verify-chain"
    return subprocess.run(
        [sys.executable, str(tool), log_rel],
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )


def test_verify_chain_passes_on_valid_log(repo_sandbox):
    _build_three_entry_log(repo_sandbox)
    res = _run_verify(repo_sandbox)
    assert res.returncode == 0, res.stdout + res.stderr
    out_lines = [json.loads(l) for l in res.stdout.strip().split("\n")]
    assert len(out_lines) == 3
    assert all(o["valid"] for o in out_lines)


def test_verify_chain_detects_tampered_to_field(repo_sandbox):
    _build_three_entry_log(repo_sandbox)
    log = Path("state/tasks.state.jsonl")
    lines = log.read_text("utf-8").strip().split("\n")
    # tamper line 2: rewrite `to` field without touching entry_hash
    e = json.loads(lines[1])
    e["to"] = "FAILED"
    lines[1] = json.dumps(e, ensure_ascii=False)
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")

    res = _run_verify(repo_sandbox)
    assert res.returncode != 0
    # last printed line should have valid=False
    last = json.loads(res.stdout.strip().split("\n")[-1])
    assert last["valid"] is False


def test_verify_chain_detects_broken_link(repo_sandbox):
    _build_three_entry_log(repo_sandbox)
    log = Path("state/tasks.state.jsonl")
    lines = log.read_text("utf-8").strip().split("\n")
    e = json.loads(lines[1])
    e["prev_hash"] = "sha256:" + ("a" * 64)
    # recompute its entry_hash so we isolate the prev_hash break
    e.pop("entry_hash", None)
    e["entry_hash"] = compute_entry_hash(e)
    lines[1] = json.dumps(e, ensure_ascii=False)
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    res = _run_verify(repo_sandbox)
    assert res.returncode != 0


# ---------- rotation.py ----------


def test_rotation_archives_and_creates_new(repo_sandbox):
    priv1, pub1 = keys_mod.register_agent("rotator.one")
    priv2, pub2 = rot_mod.rotate_keypair("rotator.one")
    assert priv1 != priv2
    assert pub1 != pub2
    # current key files now correspond to new pair
    cur_priv, cur_pub = keys_mod.load_keypair("rotator.one")
    assert cur_priv == priv2
    assert cur_pub == pub2
    # archive contains old pub
    archive_dirs = list((Path("ops/keys") / "_archive").iterdir())
    assert len(archive_dirs) == 1
    archived = archive_dirs[0] / "rotator.one.pub"
    assert archived.exists()
    assert archived.read_bytes() == pub1


def test_verify_with_archive_finds_old_key(repo_sandbox):
    priv1, pub1 = keys_mod.register_agent("rotator.two")
    msg = b"signed-before-rotation"
    sig = sign(msg, priv1)
    # rotate
    rot_mod.rotate_keypair("rotator.two")
    # current pub key would not verify; archive walk should find pub1
    assert rot_mod.verify_with_archive(msg, sig, "rotator.two") is True
