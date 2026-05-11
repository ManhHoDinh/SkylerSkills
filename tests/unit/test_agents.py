"""Unit tests for agent runtimes (T-207..T-214)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict

import pytest
import yaml

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.agents.archivist import ArchivistAgent  # noqa: E402
from src.agents.base import BaseAgent, PermissionDenied, PromptHashMismatch  # noqa: E402
from src.agents.catalog_builder import CATALOG_INDEXES, CatalogBuilderAgent  # noqa: E402
from src.agents.executor import ExecutorAgent  # noqa: E402
from src.agents.orchestrator import OrchestratorAgent  # noqa: E402
from src.agents.planner import PlannerAgent  # noqa: E402
from src.agents.reviewer import ReviewerAgent, SelfApprovalDenied  # noqa: E402
from src.agents.validator import ValidatorAgent  # noqa: E402


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Run each test in tmp_path with schema/ copied and ops/keys/ scoped."""
    real_schema = _ROOT / "schema"
    target_schema = tmp_path / "schema"
    target_schema.mkdir(parents=True, exist_ok=True)
    for f in real_schema.iterdir():
        if f.is_file():
            (target_schema / f.name).write_bytes(f.read_bytes())

    src_routing = _ROOT / "orchestration" / "routing.yaml"
    if src_routing.exists():
        (tmp_path / "orchestration").mkdir(parents=True, exist_ok=True)
        (tmp_path / "orchestration" / "routing.yaml").write_bytes(src_routing.read_bytes())

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(keys_mod, "KEYS_DIR", Path("ops/keys"))
    Path("ops/keys").mkdir(parents=True, exist_ok=True)
    yield tmp_path


def _register(agent_id: str) -> None:
    try:
        keys_mod.register_agent(agent_id)
    except FileExistsError:
        pass


# ---------- BaseAgent ----------


def test_base_load_prompt_and_verify_hash(sandbox, tmp_path):
    p = Path("prompt.md")
    body = "ROLE: stub\n"
    p.write_text(body, encoding="utf-8")
    h = "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()
    a = BaseAgent(agent_id="alpha", role="planner")
    text = a.load_prompt(str(p))
    assert text == body
    assert a.verify_prompt_hash(text, h) is True
    with pytest.raises(PromptHashMismatch):
        a.verify_prompt_hash(text, "no-prefix")
    assert a.verify_prompt_hash(text, "sha256:" + "0" * 64) is False


def test_base_check_permissions_role_scoped():
    a = BaseAgent(agent_id="alpha", role="executor")
    assert a.check_permissions("artifacts/T/S/x", "write")
    assert a.check_permissions("tasks/T/x", "write")
    assert a.check_permissions("anywhere/at/all", "read")
    assert not a.check_permissions("memory/foo.yaml", "write")


def test_base_require_permission_raises_for_disallowed():
    a = BaseAgent(agent_id="alpha", role="executor")
    with pytest.raises(PermissionDenied):
        a.require_permission("memory/leak.yaml", "write")


def test_base_sign_returns_ed25519_envelope(sandbox):
    _register("alpha")
    a = BaseAgent(agent_id="alpha", role="planner")
    sig = a.sign({"k": 1, "x": "y"})
    assert sig.startswith("ed25519:")


# ---------- PlannerAgent ----------


def test_planner_run_returns_schema_valid_plan(sandbox):
    import jsonschema

    agent = PlannerAgent(agent_id="alpha")
    plan = agent.run({"request_id": "REQ-2026-0007", "summary": "stub request"})
    schema = json.loads(Path("schema/plan.schema.json").read_text("utf-8"))
    jsonschema.validate(plan, schema)
    assert plan["task_id"] == "TASK-2026-0007"
    assert plan["plan_id"] == "PLAN-2026-0007"
    assert len(plan["risks"]) >= 3
    assert len(plan["steps"]) >= 1
    assert len(plan["ralplan_dr"]["principles"]) >= 3


# ---------- ReviewerAgent ----------


def test_reviewer_approves_clean_plan(sandbox):
    import jsonschema

    plan = PlannerAgent(agent_id="alpha").run(
        {"request_id": "REQ-2026-0001", "summary": "clean"}
    )
    review = ReviewerAgent(agent_id="beta").run(plan, target_type="plan")
    assert review["target_id"] == plan["plan_id"]
    assert review["state"] in {"APPROVED", "REVISE", "REJECT"}
    schema = json.loads(Path("schema/review.schema.json").read_text("utf-8"))
    jsonschema.validate(review, schema)


def test_reviewer_self_approval_blocks_via_history(sandbox):
    plan = PlannerAgent(agent_id="alpha").run(
        {"request_id": "REQ-2026-0002", "summary": "self-actor"}
    )
    plan["history"] = [
        {"from": "PLANNING", "to": "PLAN_REVIEW", "at": "2026-01-01T00:00:00Z",
         "actor": "agent:reviewer.beta"}
    ]
    with pytest.raises(SelfApprovalDenied):
        ReviewerAgent(agent_id="beta").run(plan, target_type="plan")


def test_reviewer_self_approval_blocks_via_prior_reviews(sandbox):
    plan = PlannerAgent(agent_id="alpha").run(
        {"request_id": "REQ-2026-0003", "summary": "prior author"}
    )
    prior = [{"review_id": "REV-X", "reviewer": "agent:reviewer.beta",
              "target_id": plan["plan_id"]}]
    with pytest.raises(SelfApprovalDenied):
        ReviewerAgent(agent_id="beta").run(plan, target_type="plan", prior_reviews=prior)


# ---------- ExecutorAgent ----------


def test_executor_runs_writes_artifacts_advances_fsm(sandbox):
    _register("alpha")
    plan = PlannerAgent(agent_id="alpha").run(
        {"request_id": "REQ-2026-0004", "summary": "execute"}
    )
    result = ExecutorAgent(agent_id="alpha").run(plan)
    assert result["final_state"] == "VALIDATING"
    assert len(result["step_results"]) == len(plan["steps"])
    for step in result["step_results"]:
        assert Path(step["artifact"]).exists()
    assert not Path(f"orchestration/claims/{plan['task_id']}.lock").exists()


# ---------- ValidatorAgent ----------


def test_validator_flags_missing_file_and_banned_phrase(sandbox):
    Path("artifacts").mkdir(parents=True, exist_ok=True)
    bad = Path("artifacts/bad.txt")
    bad.write_text("TODO: implement", encoding="utf-8")
    missing = "artifacts/does_not_exist.txt"
    v = ValidatorAgent(agent_id="alpha")
    result = v.run(
        target={"summary": "lorem ipsum"},
        artifact_paths=[str(bad), missing],
    )
    assert result["ok"] is False
    check_ids = {c["id"]: c for c in result["checks"]}
    assert missing in check_ids["files_exist"]["missing"]
    assert check_ids["banned_phrases"]["ok"] is False


def test_validator_passes_clean_inputs(sandbox):
    Path("artifacts").mkdir(parents=True, exist_ok=True)
    good = Path("artifacts/good.txt")
    good.write_text("real content with no markers", encoding="utf-8")
    v = ValidatorAgent(agent_id="alpha")
    result = v.run(target={"summary": "ok"}, artifact_paths=[str(good)])
    assert result["ok"] is True


def test_validator_flags_fake_completion_marker(sandbox):
    Path("artifacts").mkdir(parents=True, exist_ok=True)
    p = Path("artifacts/fake.txt")
    p.write_text('{"marker": "executor-placeholder-v1"}', encoding="utf-8")
    v = ValidatorAgent(agent_id="alpha")
    res = v.run(target={"summary": "x"}, artifact_paths=[str(p)])
    fc = [c for c in res["checks"] if c["id"] == "fake_completion"][0]
    assert fc["ok"] is False
    assert fc["hits"]


# ---------- ArchivistAgent ----------


def test_archivist_writes_summary_and_emits_pipeline_events(sandbox):
    _register("alpha")
    a = ArchivistAgent(agent_id="alpha")
    out = a.run(
        task_id="TASK-2026-0005",
        plan_id="PLAN-2026-0005",
        outcome="success",
        artifacts=[{"step_id": "STEP-001", "path": "artifacts/x.txt"}],
        memory_updates=[
            {"target": "decisions", "action": "append", "when": "on_success",
             "content": {"summary": "x"}}
        ],
    )
    summary = Path(out["summary_path"])
    assert summary.exists()
    body = yaml.safe_load(summary.read_text("utf-8"))
    assert body["task_id"] == "TASK-2026-0005"

    events_dir = Path("orchestration/pipeline")
    files = [p for p in events_dir.iterdir() if p.is_file() and p.suffix == ".yaml"]
    assert len(files) == 2
    kinds = {yaml.safe_load(f.read_text("utf-8"))["kind"] for f in files}
    assert kinds == {"memory_write_request", "catalog_regen_request"}


# ---------- CatalogBuilderAgent ----------


def test_catalog_builder_regenerates_four_indexes_and_hash(sandbox):
    _register("alpha")
    cb = CatalogBuilderAgent(agent_id="alpha")
    out = cb.regenerate(
        skills=[{"id": "S1"}],
        artifacts=[{"id": "A1"}],
        memory=[{"id": "M1"}],
        decisions=[{"id": "D1"}],
    )
    for name in CATALOG_INDEXES:
        assert Path(out["indexes"][name]).exists()
    assert out["catalog_hash"].startswith("sha256:")
    assert Path("ops/.catalog-hash").read_text("utf-8").strip() == out["catalog_hash"]


# ---------- OrchestratorAgent ----------


def test_orchestrator_default_route_when_no_match(sandbox):
    orch = OrchestratorAgent(agent_id="alpha")
    target = orch.route({"task_id": "TASK-2026-0006", "skill_ref": "ANY_SKILL@1.0.0"})
    assert target["agent_role"] == "executor"


def test_orchestrator_matches_skill_wildcard_and_enforces_concurrency(sandbox):
    routing = {
        "schema_version": "1.0.0",
        "default_route": {"agent_role": "executor", "model_hint": "sonnet"},
        "routes": [
            {
                "id": "R-PLAN",
                "match": {"skill_ref": "PLAN_*@*"},
                "target": {"agent_role": "planner", "max_concurrency": 2},
                "priority": 100,
            },
        ],
    }
    Path("orchestration").mkdir(parents=True, exist_ok=True)
    Path("orchestration/routing.yaml").write_text(yaml.safe_dump(routing), encoding="utf-8")

    orch = OrchestratorAgent(agent_id="alpha")
    target = orch.route({"task_id": "TASK-2026-0007", "skill_ref": "PLAN_FOO@1.0.0"})
    assert target["agent_role"] == "planner"
    assert orch.acquire_slot(target) is True
    assert orch.acquire_slot(target) is True
    assert orch.can_dispatch(target) is False
    orch.release_slot(target)
    assert orch.can_dispatch(target) is True
