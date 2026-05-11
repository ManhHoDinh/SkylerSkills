"""Unit tests for src.locks (fs_lock, backends, selector)."""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.locks import fs_lock  # noqa: E402
from src.locks.backends.filesystem import FilesystemLockBackend  # noqa: E402
from src.locks.backends.sqlite import SQLiteLockBackend  # noqa: E402
from src.locks.backends.postgres import PostgresLockBackend  # noqa: E402
from src.locks.backends.etcd import EtcdLockBackend  # noqa: E402
from src.locks.fs_lock import Lock, NotAcquired  # noqa: E402
from src.locks.selector import select_backend  # noqa: E402


@pytest.fixture
def repo_sandbox(tmp_path, monkeypatch):
    """cwd=tmp_path, schema copied, keys + claims dirs rooted there."""
    real_schema = _ROOT / "schema"
    if real_schema.exists():
        target = tmp_path / "schema"
        target.mkdir(parents=True, exist_ok=True)
        for f in real_schema.iterdir():
            if f.is_file():
                (target / f.name).write_bytes(f.read_bytes())
    monkeypatch.chdir(tmp_path)
    new_keys_dir = Path("ops/keys")
    new_claims_dir = Path("orchestration/claims")
    monkeypatch.setattr(keys_mod, "KEYS_DIR", new_keys_dir)
    monkeypatch.setattr(fs_lock, "CLAIMS_DIR", new_claims_dir)
    new_keys_dir.mkdir(parents=True, exist_ok=True)
    new_claims_dir.mkdir(parents=True, exist_ok=True)
    yield tmp_path


def _register(agent_id: str) -> None:
    keys_mod.register_agent(agent_id)


# ---------- fs_lock ----------


def test_acquire_then_reacquire_returns_not_acquired(repo_sandbox):
    _register("executor.alpha")
    _register("executor.beta")
    lock = fs_lock.acquire(
        task_id="TASK-2026-0001",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    assert isinstance(lock, Lock)
    assert lock.body["agent_id"] == "agent:executor.alpha"
    assert lock.path.exists()
    second = fs_lock.acquire(
        task_id="TASK-2026-0001",
        agent_id="agent:executor.beta",
        lease_ttl_seconds=60,
        signing_agent_id="executor.beta",
    )
    assert isinstance(second, NotAcquired)


def test_acquired_lock_validates_against_schema(repo_sandbox):
    _register("executor.alpha")
    lock = fs_lock.acquire(
        task_id="TASK-2026-0002",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    body = json.loads(lock.path.read_text())
    assert body["task_id"] == "TASK-2026-0002"
    assert body["lock_nonce"]
    assert body["signature"].startswith("ed25519:")
    assert len(body["lock_nonce"]) == 32


def test_renew_updates_renewed_at_without_changing_nonce(repo_sandbox):
    _register("executor.alpha")
    lock = fs_lock.acquire(
        task_id="TASK-2026-0003",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    original_nonce = lock.body["lock_nonce"]
    ok = fs_lock.renew(
        task_id="TASK-2026-0003",
        agent_id="agent:executor.alpha",
        signing_agent_id="executor.alpha",
    )
    assert ok is True
    body = json.loads(lock.path.read_text())
    assert body["lock_nonce"] == original_nonce
    assert body["renewed_at"] is not None


def test_renew_wrong_owner_fails(repo_sandbox):
    _register("executor.alpha")
    fs_lock.acquire(
        task_id="TASK-2026-0004",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    ok = fs_lock.renew("TASK-2026-0004", "agent:executor.beta")
    assert ok is False


def test_release_unlinks_file(repo_sandbox):
    _register("executor.alpha")
    lock = fs_lock.acquire(
        task_id="TASK-2026-0005",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    assert lock.path.exists()
    ok = fs_lock.release("TASK-2026-0005", "agent:executor.alpha")
    assert ok is True
    assert not lock.path.exists()


def test_release_wrong_owner_does_not_unlink(repo_sandbox):
    _register("executor.alpha")
    lock = fs_lock.acquire(
        task_id="TASK-2026-0006",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    ok = fs_lock.release("TASK-2026-0006", "agent:executor.beta")
    assert ok is False
    assert lock.path.exists()


def test_is_expired_stale_timestamp(repo_sandbox):
    body = {
        "task_id": "TASK-2026-0007",
        "agent_id": "agent:executor.alpha",
        "claimed_at": (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "renewed_at": None,
        "lease_ttl_seconds": 60,
        "lock_nonce": "a" * 32,
        "signature": "ed25519:fake",
    }
    assert fs_lock.is_expired(body) is True


def test_is_expired_fresh_timestamp(repo_sandbox):
    body = {
        "task_id": "TASK-2026-0008",
        "agent_id": "agent:executor.alpha",
        "claimed_at": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "renewed_at": None,
        "lease_ttl_seconds": 60,
        "lock_nonce": "a" * 32,
        "signature": "ed25519:fake",
    }
    assert fs_lock.is_expired(body) is False


def test_is_expired_respects_renewed_at(repo_sandbox):
    now = datetime.now(timezone.utc)
    body = {
        "task_id": "TASK-2026-0009",
        "agent_id": "agent:executor.alpha",
        "claimed_at": (now - timedelta(seconds=600)).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "renewed_at": now.isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "lease_ttl_seconds": 60,
        "lock_nonce": "a" * 32,
        "signature": "ed25519:fake",
    }
    assert fs_lock.is_expired(body) is False


def test_reclaim_replaces_lock_atomically(repo_sandbox, monkeypatch):
    _register("executor.alpha")
    _register("executor.beta")
    # acquire stale lock
    fs_lock.acquire(
        task_id="TASK-2026-0010",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    # mutate file to look stale
    path = Path("orchestration/claims/TASK-2026-0010.lock").resolve()
    body = json.loads(path.read_text())
    stale_ts = (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat(timespec="microseconds").replace("+00:00", "Z")
    body["claimed_at"] = stale_ts
    path.write_text(json.dumps(body))

    transitions: list = []

    def fake_emit(**kwargs):
        transitions.append(kwargs)

    import types
    import src.state_machine as _sm_pkg
    fake_writer = types.SimpleNamespace(append_transition=fake_emit)
    monkeypatch.setitem(sys.modules, "src.state_machine.writer", fake_writer)
    monkeypatch.setattr(_sm_pkg, "writer", fake_writer, raising=False)

    new_lock = fs_lock.reclaim(
        task_id="TASK-2026-0010",
        reclaimer_agent_id="agent:executor.beta",
        signing_agent_id="executor.beta",
    )
    assert isinstance(new_lock, Lock)
    assert new_lock.body["agent_id"] == "agent:executor.beta"
    assert transitions and transitions[0]["on"] == "lease_expired_reclaim"
    # file now holds new owner's body
    body_after = json.loads(path.read_text())
    assert body_after["agent_id"] == "agent:executor.beta"


def test_reclaim_fresh_lock_raises(repo_sandbox, monkeypatch):
    _register("executor.alpha")
    _register("executor.beta")
    fs_lock.acquire(
        task_id="TASK-2026-0011",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    import types
    monkeypatch.setitem(sys.modules, "src.state_machine.writer", types.SimpleNamespace(append_transition=lambda **kw: None))
    with pytest.raises(NotAcquired):
        fs_lock.reclaim(
            task_id="TASK-2026-0011",
            reclaimer_agent_id="agent:executor.beta",
            signing_agent_id="executor.beta",
        )


# ---------- filesystem backend ----------


def test_filesystem_backend_acquire_release(repo_sandbox):
    _register("executor.alpha")
    backend = FilesystemLockBackend()
    lock = backend.acquire(
        task_id="TASK-2026-0012",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    assert isinstance(lock, Lock)
    assert backend.release("TASK-2026-0012", "agent:executor.alpha") is True


# ---------- sqlite backend ----------


def test_sqlite_backend_basic_acquire(repo_sandbox):
    _register("executor.alpha")
    backend = SQLiteLockBackend(str(repo_sandbox / "claims.db"))
    lock = backend.acquire(
        task_id="TASK-2026-0020",
        agent_id="agent:executor.alpha",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    assert isinstance(lock, Lock)
    second = backend.acquire(
        task_id="TASK-2026-0020",
        agent_id="agent:executor.beta",
        lease_ttl_seconds=60,
        signing_agent_id="executor.alpha",
    )
    assert isinstance(second, NotAcquired)


def test_sqlite_backend_threaded_race(repo_sandbox):
    _register("executor.alpha")
    db = str(repo_sandbox / "race.db")
    # init schema once
    SQLiteLockBackend(db)
    results = []
    barrier = threading.Barrier(10)

    def worker():
        backend = SQLiteLockBackend(db)
        barrier.wait()
        r = backend.acquire(
            task_id="TASK-2026-0021",
            agent_id="agent:executor.alpha",
            lease_ttl_seconds=60,
            signing_agent_id="executor.alpha",
        )
        results.append(r)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wins = [r for r in results if isinstance(r, Lock)]
    losses = [r for r in results if isinstance(r, NotAcquired)]
    assert len(wins) == 1
    assert len(losses) == 9


# ---------- selector ----------


def test_selector_filesystem_for_small_count(repo_sandbox):
    backend = select_backend(5)
    assert isinstance(backend, FilesystemLockBackend)


def test_selector_sqlite_for_medium_count(repo_sandbox):
    backend = select_backend(50, sqlite_db_path=str(repo_sandbox / "sel.db"))
    assert isinstance(backend, SQLiteLockBackend)


def test_selector_postgres_default_for_large_count(repo_sandbox, monkeypatch):
    monkeypatch.delenv("ORCH_COORDINATOR", raising=False)
    backend = select_backend(500)
    assert isinstance(backend, PostgresLockBackend)


def test_selector_etcd_when_env_set(repo_sandbox, monkeypatch):
    monkeypatch.setenv("ORCH_COORDINATOR", "etcd")
    backend = select_backend(500)
    assert isinstance(backend, EtcdLockBackend)
