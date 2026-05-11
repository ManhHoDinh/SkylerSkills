#!/usr/bin/env python3
"""50-agent x 1000-trial lock contention harness (T-410).

For each trial:
  - 50 threads race to acquire the same fs_lock on a single task_id.
  - Exactly one MUST win; the other 49 MUST receive NotAcquired.
  - All threads are synchronised on a Barrier so the race is maximal.

Exits 0 when every trial passes; non-zero on the first invariant
violation, with a JSON summary on stdout.

Usage
-----
    python3 tests/contention/harness.py --trials 1000 --agents 50

Default thread count is 50, default trial count is 1000.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import List

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.locks import fs_lock  # noqa: E402
from src.locks.fs_lock import Lock, NotAcquired  # noqa: E402


def _materialise_schema(target: Path) -> None:
    real_schema = _ROOT / "schema"
    if not real_schema.exists():
        return
    dst = target / "schema"
    dst.mkdir(parents=True, exist_ok=True)
    for f in real_schema.iterdir():
        if f.is_file():
            (dst / f.name).write_bytes(f.read_bytes())


def _run_trial(trial_idx: int, agents: int, lease_ttl: int) -> dict:
    """One trial: spin up `agents` threads racing for one task lock."""
    task_id = f"TASK-2026-{1000 + trial_idx:04d}"
    barrier = threading.Barrier(agents)
    results: List[object] = []
    results_lock = threading.Lock()

    def worker(idx: int) -> None:
        agent_id = f"agent:executor.thread{idx}"
        barrier.wait()
        r = fs_lock.acquire(
            task_id=task_id,
            agent_id=agent_id,
            lease_ttl_seconds=lease_ttl,
            signing_agent_id="executor.shared",
        )
        with results_lock:
            results.append(r)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(agents)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    wins = [r for r in results if isinstance(r, Lock)]
    losses = [r for r in results if isinstance(r, NotAcquired)]
    ok = len(wins) == 1 and len(losses) == agents - 1

    # release the winning lock so the lock file doesn't pile up.
    if wins:
        winner: Lock = wins[0]
        winner_actor = winner.body.get("actor", "")
        agent_id = (
            winner_actor[len("agent:") :] if winner_actor.startswith("agent:") else winner_actor
        )
        try:
            fs_lock.release(task_id=task_id, agent_id=agent_id)
        except Exception:
            pass

    return {
        "trial": trial_idx,
        "task_id": task_id,
        "wins": len(wins),
        "losses": len(losses),
        "ok": ok,
    }


def run_harness(*, trials: int, agents: int, lease_ttl: int, verbose: bool) -> int:
    sandbox = Path(tempfile.mkdtemp(prefix="contention-harness-"))
    _materialise_schema(sandbox)
    cwd_was = os.getcwd()
    os.chdir(sandbox)
    keys_dir_was = keys_mod.KEYS_DIR
    claims_dir_was = fs_lock.CLAIMS_DIR
    keys_mod.KEYS_DIR = Path("ops/keys")
    fs_lock.CLAIMS_DIR = Path("orchestration/claims")
    keys_mod.KEYS_DIR.mkdir(parents=True, exist_ok=True)
    fs_lock.CLAIMS_DIR.mkdir(parents=True, exist_ok=True)

    summary = {
        "agents": agents,
        "trials": trials,
        "lease_ttl_seconds": lease_ttl,
        "started_at": time.time(),
        "failures": [],
        "ok_trials": 0,
    }
    exit_code = 0
    try:
        keys_mod.register_agent("executor.shared")
        for trial_idx in range(trials):
            res = _run_trial(trial_idx, agents, lease_ttl)
            if not res["ok"]:
                summary["failures"].append(res)
                exit_code = 1
                if verbose:
                    print(json.dumps(res), flush=True)
                break
            summary["ok_trials"] += 1
            if verbose and trial_idx % 100 == 0:
                print(json.dumps({"progress": trial_idx, "ok": True}), flush=True)
    finally:
        keys_mod.KEYS_DIR = keys_dir_was
        fs_lock.CLAIMS_DIR = claims_dir_was
        os.chdir(cwd_was)
        shutil.rmtree(sandbox, ignore_errors=True)

    summary["ended_at"] = time.time()
    summary["duration_seconds"] = summary["ended_at"] - summary["started_at"]
    summary["exit_code"] = exit_code
    print(json.dumps(summary, indent=2, sort_keys=True))
    return exit_code


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description="50-agent x 1000-trial lock contention harness.")
    ap.add_argument("--trials", type=int, default=1000)
    ap.add_argument("--agents", type=int, default=50)
    ap.add_argument("--lease-ttl", type=int, default=60)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)
    return run_harness(
        trials=args.trials,
        agents=args.agents,
        lease_ttl=args.lease_ttl,
        verbose=args.verbose,
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
