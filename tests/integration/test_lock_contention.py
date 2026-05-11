"""50-thread filesystem lock contention test (T-410 stub)."""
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
from src.locks import fs_lock  # noqa: E402
from src.locks.fs_lock import Lock, NotAcquired  # noqa: E402


@pytest.fixture
def repo_sandbox(tmp_path, monkeypatch):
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


def test_fifty_thread_race_exactly_one_winner(repo_sandbox):
    # one shared signing key for all 50 agents (per spec: one task, many racers)
    keys_mod.register_agent("executor.shared")
    task_id = "TASK-2026-0099"
    n = 50
    results: list = []
    results_lock = threading.Lock()
    barrier = threading.Barrier(n)

    def worker(idx: int):
        agent_id = f"agent:executor.thread{idx}"
        barrier.wait()
        r = fs_lock.acquire(
            task_id=task_id,
            agent_id=agent_id,
            lease_ttl_seconds=60,
            signing_agent_id="executor.shared",
        )
        with results_lock:
            results.append(r)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    wins = [r for r in results if isinstance(r, Lock)]
    losses = [r for r in results if isinstance(r, NotAcquired)]
    assert len(wins) == 1, f"expected exactly 1 winner, got {len(wins)}"
    assert len(losses) == n - 1, f"expected {n - 1} losses, got {len(losses)}"
