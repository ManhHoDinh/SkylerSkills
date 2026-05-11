"""Unit tests for memory writer + marker + reader (T-212, T-216, T-217)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.memory import marker as marker_mod  # noqa: E402
from src.memory import reader as reader_mod  # noqa: E402
from src.memory.reader import TamperingError, history_chain, list_active, read_current  # noqa: E402
from src.agents.memory_writer import MemoryWriter, PermissionError_  # noqa: E402


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """cwd sandbox with own ops/keys + memory + schema copy."""
    real_schema = _ROOT / "schema"
    if real_schema.exists():
        target = tmp_path / "schema"
        target.mkdir(parents=True, exist_ok=True)
        for f in real_schema.iterdir():
            if f.is_file():
                (target / f.name).write_bytes(f.read_bytes())

    monkeypatch.chdir(tmp_path)
    new_keys = Path("ops/keys")
    new_keys.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(keys_mod, "KEYS_DIR", new_keys)
    # memory roots are relative paths in our modules. monkeypatching cwd is
    # enough since marker/reader/writer use Path("memory") at call time.
    Path("memory").mkdir(parents=True, exist_ok=True)
    for sub in ("decisions", "known-issues", "reusable-knowledge", "architecture", "conventions"):
        (Path("memory") / sub).mkdir(parents=True, exist_ok=True)
    yield tmp_path


def _register(agent_id: str) -> None:
    try:
        keys_mod.register_agent(agent_id)
    except FileExistsError:
        pass


# --------- write + read ---------


def test_write_entry_creates_signed_file_and_updates_index(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e = w.write_entry(
        memory_type="decision",
        content={"title": "x", "decision": "y"},
        source_task_id="TASK-2026-0001",
        signing_agent_id="memory_writer.alpha",
        tags=["arch"],
    )
    assert e["entry_id"] == "ADR-001"
    assert e["status"] == "active"
    assert e["signature"].startswith("ed25519:")

    final = Path("memory/decisions/ADR-001.yaml")
    assert final.exists()
    with open(final, "r") as fp:
        on_disk = yaml.safe_load(fp)
    assert on_disk["entry_id"] == "ADR-001"

    idx = yaml.safe_load(Path("memory/index.yaml").read_text("utf-8"))
    ids = [e["entry_id"] for e in idx["entries"]]
    assert "ADR-001" in ids


def test_write_three_entries_have_sequential_ids(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    a = w.write_entry("decision", {"k": 1}, "T1", "memory_writer.alpha")
    b = w.write_entry("decision", {"k": 2}, "T2", "memory_writer.alpha")
    c = w.write_entry("known_issue", {"k": 3}, "T3", "memory_writer.alpha")
    assert (a["entry_id"], b["entry_id"], c["entry_id"]) == ("ADR-001", "ADR-002", "KI-001")


def test_reusable_knowledge_starts_pending_review(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e = w.write_entry("reusable_knowledge", {"k": 1}, "T1", "memory_writer.alpha")
    assert e["entry_id"] == "RK-001"
    assert e["status"] == "pending_review"


# --------- supersede ---------


def test_supersede_writes_new_entry_and_marker_atomically(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")
    new, mk = w.supersede(
        old_entry_id=e1["entry_id"],
        new_content={"k": "v2"},
        source_task_id="T2",
        signing_agent_id="memory_writer.alpha",
        reason="updated decision",
    )
    assert new["entry_id"] == "ADR-002"
    assert new["supersedes_id"] == "ADR-001"
    assert mk["old_entry_id"] == "ADR-001"
    assert mk["new_entry_id"] == "ADR-002"
    assert mk["signature"].startswith("ed25519:")
    assert marker_mod.verify_marker_signature(mk) is True

    new_path = Path("memory/decisions/ADR-002.yaml")
    marker_path = Path(f"memory/decisions/.supersessions/{mk['marker_id']}.yaml")
    assert new_path.exists()
    assert marker_path.exists()

    done = list(Path("memory/.staging/.done").iterdir())
    assert len(done) == 1
    assert done[0].name.endswith(".batch.yaml")


def test_reader_returns_new_entry_after_supersede(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")
    new, _mk = w.supersede(
        old_entry_id=e1["entry_id"],
        new_content={"k": "v2"},
        source_task_id="T2",
        signing_agent_id="memory_writer.alpha",
        reason="updated",
    )
    current = read_current("ADR-001", "decision")
    assert current["entry_id"] == new["entry_id"]
    assert current["content"]["k"] == "v2"


def test_reader_history_chain_walks_supersessions(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")
    e2, _ = w.supersede(e1["entry_id"], {"k": "v2"}, "T2", "memory_writer.alpha", "r1")
    e3, _ = w.supersede(e2["entry_id"], {"k": "v3"}, "T3", "memory_writer.alpha", "r2")
    chain = history_chain("ADR-001", "decision")
    assert [c["entry_id"] for c in chain] == [e1["entry_id"], e2["entry_id"], e3["entry_id"]]


def test_reader_raises_on_forged_marker(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")
    _new, mk = w.supersede(
        e1["entry_id"], {"k": "v2"}, "T2", "memory_writer.alpha", "reason"
    )
    # tamper marker file on disk
    mk_path = Path(f"memory/decisions/.supersessions/{mk['marker_id']}.yaml")
    data = yaml.safe_load(mk_path.read_text("utf-8"))
    data["reason"] = "tampered"
    mk_path.write_text(yaml.safe_dump(data, sort_keys=True), encoding="utf-8")
    with pytest.raises(TamperingError):
        read_current("ADR-001", "decision")


def test_list_active_excludes_superseded(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")
    e2 = w.write_entry("decision", {"k": "v2"}, "T1", "memory_writer.alpha")
    new, _mk = w.supersede(
        e1["entry_id"], {"k": "v3"}, "T2", "memory_writer.alpha", "r"
    )
    active_ids = sorted(a["entry_id"] for a in list_active("decision"))
    # e1 is superseded by new. e2 stands. new also stands (terminal).
    assert e1["entry_id"] not in active_ids
    assert e2["entry_id"] in active_ids
    assert new["entry_id"] in active_ids


# --------- quarantine ---------


def test_quarantine_requires_orchestrator(sandbox):
    _register("memory_writer.alpha")
    _register("orchestrator.root")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")

    with pytest.raises(PermissionError_):
        w.quarantine(e1["entry_id"], "bad", "memory_writer.alpha")

    mk = w.quarantine(e1["entry_id"], "bad", "orchestrator.root")
    assert mk["old_entry_id"] == mk["new_entry_id"] == "ADR-001"
    assert mk["reason"].startswith("quarantine:")
    assert marker_mod.verify_marker_signature(mk) is True


# --------- no in-place edits ---------


def test_no_in_place_edits_after_supersede(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")

    final = Path("memory/decisions/ADR-001.yaml")
    before_bytes = final.read_bytes()
    before_mtime = final.stat().st_mtime_ns
    time.sleep(0.01)

    w.supersede(e1["entry_id"], {"k": "v2"}, "T2", "memory_writer.alpha", "r")

    after_bytes = final.read_bytes()
    after_mtime = final.stat().st_mtime_ns
    assert before_bytes == after_bytes
    assert before_mtime == after_mtime


# --------- verify-supersession-chains tool ---------


def _run_tool(tool: str, cwd: Path):
    return subprocess.run(
        [sys.executable, str(_ROOT / "tools" / tool)],
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )


def test_verify_chains_passes_on_clean(sandbox):
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")
    w.supersede(e1["entry_id"], {"k": "v2"}, "T2", "memory_writer.alpha", "r")
    res = _run_tool("verify-supersession-chains", sandbox)
    assert res.returncode == 0, res.stdout + res.stderr
    report = json.loads(res.stdout.strip().split("\n")[-1])
    assert report["ok"] is True
    assert report["total_markers"] == 1


def test_verify_chains_detects_forged_marker_fixture(sandbox):
    """Adversarial fixture: marker with bad signature; tool must exit non-zero."""
    # build a valid setup first
    _register("memory_writer.alpha")
    w = MemoryWriter()
    e1 = w.write_entry("decision", {"k": "v1"}, "T1", "memory_writer.alpha")
    new, mk = w.supersede(e1["entry_id"], {"k": "v2"}, "T2", "memory_writer.alpha", "r")
    # forge: rewrite marker reason on disk so signature no longer matches
    mk_path = Path(f"memory/decisions/.supersessions/{mk['marker_id']}.yaml")
    data = yaml.safe_load(mk_path.read_text("utf-8"))
    data["reason"] = "FORGED"
    mk_path.write_text(yaml.safe_dump(data, sort_keys=True), encoding="utf-8")

    res = _run_tool("verify-supersession-chains", sandbox)
    assert res.returncode != 0
    report = json.loads(res.stdout.strip().split("\n")[-1])
    assert report["ok"] is False
    kinds = {e["kind"] for e in report["errors"]}
    assert "bad_signature" in kinds


def test_verify_append_only_bootstrap_mode_when_no_repo(sandbox):
    """Outside a git repo the tool warns and exits 0."""
    res = _run_tool("verify-append-only", sandbox)
    assert res.returncode == 0
    report = json.loads(res.stdout.strip().split("\n")[-1])
    assert report["ok"] is True
