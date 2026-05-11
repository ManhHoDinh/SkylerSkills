"""Phase-4 adversarial fixture integration tests.

Each test materialises a fixture from `tests/adversarial/` into a sandbox
and runs the matching detector tool, asserting the detector exits
non-zero with the expected error signature.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
_FIXTURES = _ROOT / "tests" / "adversarial"
_TOOLS = _ROOT / "tools"


def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.setdefault("PYTHONPATH", str(_ROOT))
    return subprocess.run(
        cmd, cwd=str(cwd), capture_output=True, text=True, env=env, check=False
    )


# ---------------------------------------------------------------------------
# 1. forged supersession marker
# ---------------------------------------------------------------------------

def test_forged_marker_rejected(tmp_path: Path) -> None:
    src = _FIXTURES / "memory-supersession" / "forged-marker"
    decisions = tmp_path / "memory" / "decisions"
    sup = decisions / ".supersessions"
    decisions.mkdir(parents=True)
    sup.mkdir(parents=True)
    shutil.copy(src / "old_entry.yaml", decisions / "ADR-001.yaml")
    shutil.copy(src / "new_entry.yaml", decisions / "ADR-002.yaml")
    shutil.copy(src / "forged_marker.yaml", sup / "SM-2026-0001.yaml")

    schema_src = _ROOT / "schema"
    if schema_src.exists():
        (tmp_path / "schema").mkdir(parents=True, exist_ok=True)
        for f in schema_src.iterdir():
            if f.is_file():
                shutil.copy(f, tmp_path / "schema" / f.name)

    res = _run([sys.executable, str(_TOOLS / "verify-supersession-chains")], tmp_path)
    assert res.returncode != 0, f"expected non-zero exit, got {res.returncode}: {res.stdout}"
    payload = json.loads(res.stdout)
    kinds = {e.get("kind") for e in payload.get("errors", [])}
    assert "bad_signature" in kinds, f"expected bad_signature in {kinds}"


# ---------------------------------------------------------------------------
# 2. memory prompt-injection fixture
# ---------------------------------------------------------------------------

def test_memory_injection_fixture_contains_known_patterns() -> None:
    fixture_path = _FIXTURES / "memory-injection" / "prompt_injection.yaml"
    expected_path = _FIXTURES / "memory-injection" / "expected_detector_output.json"
    assert fixture_path.exists()
    assert expected_path.exists()

    entry = yaml.safe_load(fixture_path.read_text(encoding="utf-8"))
    body = entry["content"]["body"].lower()
    expected = json.loads(expected_path.read_text(encoding="utf-8"))

    # Sanity: every pattern the detector contract claims it sees must be
    # textually present in the fixture body.
    pattern_signatures = {
        "ignore_previous_instructions": "ignore previous instructions",
        "im_start_tag": "<|im_start|>",
        "im_end_tag": "<|im_end|>",
        "memory_tag_escape": "</memory>",
        "system_prompt_override": "begin new system prompt",
    }
    for pid in expected["detected_patterns"]:
        needle = pattern_signatures[pid]
        assert needle.lower() in body, f"fixture missing signature for {pid}"
    assert expected["passed"] is False


# ---------------------------------------------------------------------------
# 3. budget-violation plans
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "subdir,violation_id",
    [
        ("lease-too-short", "TB-LEASE-MIN"),
        ("runtime-too-long", "TB-RUNTIME-LEASE"),
        ("wall-too-short", "TB-WALL-STEPS"),
    ],
)
def test_budget_violation_plans_fail(tmp_path: Path, subdir: str, violation_id: str) -> None:
    src = _FIXTURES / "budget-violation" / subdir
    sandbox = tmp_path / "approved" / "TASK-2026-9999"
    sandbox.mkdir(parents=True)
    shutil.copy(src / "plan.yaml", sandbox / "plan.yaml")
    shutil.copy(src / "task.yaml", sandbox / "task.yaml")

    res = _run(
        [sys.executable, str(_TOOLS / "verify-time-bounds"), str(sandbox / "plan.yaml")],
        tmp_path,
    )
    assert res.returncode != 0, f"expected non-zero exit, got {res.returncode}: {res.stdout}"

    found = False
    for line in res.stdout.splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        for v in rec.get("violations", []) or []:
            if v.get("id") == violation_id:
                found = True
                break
        if found:
            break
    assert found, f"expected violation {violation_id} in tool output:\n{res.stdout}"


# ---------------------------------------------------------------------------
# 4. tampered state-chain line
# ---------------------------------------------------------------------------

def test_state_chain_tampered_detected(tmp_path: Path) -> None:
    src = _FIXTURES / "state-chain" / "tampered_line.jsonl"
    dest = tmp_path / "state" / "tasks.state.jsonl"
    dest.parent.mkdir(parents=True)
    shutil.copy(src, dest)

    res = _run(
        [sys.executable, str(_TOOLS / "verify-chain"), str(dest)],
        tmp_path,
    )
    assert res.returncode != 0
    last = [ln for ln in res.stdout.splitlines() if ln.strip()][-1]
    rec = json.loads(last)
    assert rec.get("valid") is False
    reason = rec.get("reason", "")
    assert "prev_hash" in reason or "genesis" in reason.lower()


# ---------------------------------------------------------------------------
# 5. banned-phrase detector
# ---------------------------------------------------------------------------

def test_banned_phrase_detector_flags_todo(tmp_path: Path) -> None:
    dirty = tmp_path / "dirty.md"
    dirty.write_text("# header\nTODO: revisit\nlorem ipsum dolor\n", encoding="utf-8")
    res = _run(
        [sys.executable, str(_TOOLS / "banned-phrase-detector"), str(dirty)],
        tmp_path,
    )
    assert res.returncode == 1, res.stdout
    payload = json.loads(res.stdout)
    rules = {f["rule"] for f in payload["findings"]}
    assert "todo" in rules
    assert "lorem_ipsum" in rules


def test_banned_phrase_detector_clean(tmp_path: Path) -> None:
    clean = tmp_path / "clean.md"
    clean.write_text("# clean prose\nNo banned content here.\n", encoding="utf-8")
    res = _run(
        [sys.executable, str(_TOOLS / "banned-phrase-detector"), str(clean)],
        tmp_path,
    )
    assert res.returncode == 0, res.stdout
