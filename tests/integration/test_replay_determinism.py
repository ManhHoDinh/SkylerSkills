"""Integration test for tools/replay-bench (T-302).

Drives the replay benchmark end-to-end and asserts:
  * The benchmark exits 0 in the happy path.
  * Primary + replay artifact counts match.
  * The signature-stripped hash sets are byte-identical (no differing files).
  * The benchmark detects deliberate artifact tampering.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

REPLAY_BENCH = _ROOT / "tools" / "replay-bench"
HARNESS = _ROOT / "harness" / "e2e.sh"


def _env() -> dict:
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", str(_ROOT))
    return env


def _run_replay(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(REPLAY_BENCH), *args],
        capture_output=True, text=True, env=_env(),
    )


def _run_harness(work_dir: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(HARNESS), "--work-dir", str(work_dir), "--keep-work-dir", *extra],
        capture_output=True, text=True, env=_env(),
    )


def test_replay_bench_end_to_end_byte_identical(tmp_path):
    res = _run_replay("--keep", "--json", "--ack-deadline", "10.0")
    assert res.returncode == 0, (
        f"replay-bench exit={res.returncode}\n"
        f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
    )
    report = json.loads(res.stdout)
    assert report["ok"] is True, json.dumps(report, indent=2, sort_keys=True)

    inner = report["report"]
    assert inner["primary_count"] > 0
    assert inner["primary_count"] == inner["replay_count"]
    assert not inner["differing"]
    assert not inner["only_in_primary"]
    assert not inner["only_in_replay"]


def test_replay_bench_detects_tampering(tmp_path):
    primary = tmp_path / "primary"
    replay = tmp_path / "replay"

    # 1. Primary run.
    res1 = _run_harness(primary)
    assert res1.returncode == 0, res1.stderr

    # 2. Replay run reusing the same keys.
    res2 = _run_harness(replay, "--keys-from", str(primary / "ops" / "keys"))
    assert res2.returncode == 0, res2.stderr

    # 3. Sanity: replay-bench reports clean before tampering.
    res_ok = _run_replay(
        "--primary", str(primary),
        "--replay", str(replay),
        "--json",
        "--keep",
    )
    assert res_ok.returncode == 0, res_ok.stderr
    report_ok = json.loads(res_ok.stdout)
    assert report_ok["ok"] is True

    # 4. Tamper with one replay artifact — change a real field so the
    # signature-stripped canonical hash diverges.  (Appending a comment
    # wouldn't surface because YAML parsing drops comments.)
    import yaml

    tampered = replay / "tasks/done/TASK-2026-0001/summary.yaml"
    body = yaml.safe_load(tampered.read_text("utf-8"))
    body["outcome"] = "tampered_value"
    tampered.write_text(yaml.safe_dump(body, sort_keys=True), encoding="utf-8")

    res_bad = _run_replay(
        "--primary", str(primary),
        "--replay", str(replay),
        "--json",
        "--keep",
    )
    assert res_bad.returncode == 1, (
        f"expected replay-bench to FAIL after tampering, got exit "
        f"{res_bad.returncode}\nstdout:\n{res_bad.stdout}"
    )
    report_bad = json.loads(res_bad.stdout)
    assert report_bad["ok"] is False
    diff_paths = {d["path"] for d in report_bad["report"]["differing"]}
    assert "tasks/done/TASK-2026-0001/summary.yaml" in diff_paths
