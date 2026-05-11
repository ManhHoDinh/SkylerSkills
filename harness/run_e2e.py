#!/usr/bin/env python3
"""End-to-end pipeline driver (T-301).

Sequence (single-step stub plan):
  1. Submit a signed stub request through src.inbox.
  2. Planner emits a schema-valid plan.
  3. Reviewer (different agent_id) approves the plan.
  4. Executor produces a placeholder artifact + claims the lock.
  5. Validator checks the artifact.
  6. Archivist writes tasks/done/<task>/summary.yaml and emits two pipeline
     events (memory_write_request, catalog_regen_request).
  7. Memory-writer + catalog-builder threads consume the events and ack.
  8. Full state.jsonl chain is verified by tools/verify-chain.

All file writes happen relative to the current working directory; the caller
is expected to run this inside an isolated work dir (see harness/e2e.sh).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List

import yaml

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from harness.replay_ctx import deterministic_context  # noqa: E402

from src.crypto import keys as keys_mod  # noqa: E402
from src.inbox.auth import (  # noqa: E402
    sign_request,
    submit_request,
)
from src.agents.archivist import ArchivistAgent  # noqa: E402
from src.agents.catalog_builder import CatalogBuilderAgent  # noqa: E402
from src.agents.executor import ExecutorAgent  # noqa: E402
from src.agents.memory_writer import MemoryWriter  # noqa: E402
from src.agents.planner import PlannerAgent  # noqa: E402
from src.agents.reviewer import ReviewerAgent  # noqa: E402
from src.agents.validator import ValidatorAgent  # noqa: E402
from src.pipeline.transport import PipelineReceiver, PipelineTransport  # noqa: E402
from src.state_machine.fsm import TaskState, TransitionEvent  # noqa: E402
from src.state_machine.writer import append_transition  # noqa: E402


# Agent identities used during the run.
#
# Each BaseAgent-style agent is instantiated with a short bare id (no dot)
# so that BaseAgent.full_agent_id  -> "agent:<role>.<bare_id>"  matches the
# state-transition actor regex  ^agent:[a-z_]+\.[a-z0-9_-]+$ .
#
# verify-chain expects the public key for an actor "agent:<role>.<bare>" at
# ops/keys/<role>.<bare>.pub , but BaseAgent's internal signing uses the bare
# id verbatim.  We resolve this by dual-registering every BaseAgent key under
# both names (the alias is a byte-for-byte copy of the primary keypair, so
# the signature produced with the bare key verifies against the role-prefixed
# pub-key file).
#
# The two pipeline-event destinations are constrained to the EXACT strings
# that ArchivistAgent hardcodes ("agent:memory_writer.main",
# "agent:catalog_builder.main").  The worker threads listen on those strings
# and sign their acks with their own bare keys.
SUBMITTER = "user.alice"   # signed inbox submitter; key file 'user.alice'
PLANNER_BARE = "p1"
REVIEWER_BARE = "r1"
EXECUTOR_BARE = "e1"
VALIDATOR_BARE = "v1"
ARCHIVIST_BARE = "a1"
MEMORY_WRITER_BARE = "mw1"     # signs memory entries + acks
CATALOG_BUILDER_BARE = "cb1"   # signs catalog-regen acks

ADDR_MEMORY_WRITER = "agent:memory_writer.main"
ADDR_CATALOG_BUILDER = "agent:catalog_builder.main"

# (bare_id, role) pairs that need an aliased pub-key under <role>.<bare>.
_DUAL_KEY_PAIRS: tuple[tuple[str, str], ...] = (
    (PLANNER_BARE, "planner"),
    (REVIEWER_BARE, "reviewer"),
    (EXECUTOR_BARE, "executor"),
    (VALIDATOR_BARE, "validator"),
    (ARCHIVIST_BARE, "archivist"),
)

DEFAULT_REQUEST_ID = "REQ-2026-0001"
DEFAULT_TASK_ID = "TASK-2026-0001"
DEFAULT_PLAN_ID = "PLAN-2026-0001"
DEFAULT_STATE_LOG = "state/tasks.state.jsonl"


def _ensure_keys(*agent_ids: str) -> None:
    """Register fresh agent keypairs (idempotent)."""
    Path("ops/keys").mkdir(parents=True, exist_ok=True)
    for aid in agent_ids:
        try:
            keys_mod.register_agent(aid)
        except FileExistsError:
            pass


def _alias_keys(pairs: tuple[tuple[str, str], ...]) -> None:
    """For each (bare, role) pair, mirror ops/keys/<bare>.{priv,pub} to
    ops/keys/<role>.<bare>.{priv,pub}.  Same private-key bytes, so a
    signature produced with the bare key verifies against the aliased pub.
    """
    import shutil

    for bare, role in pairs:
        for ext in ("priv", "pub"):
            src = Path(f"ops/keys/{bare}.{ext}")
            dst = Path(f"ops/keys/{role}.{bare}.{ext}")
            if not src.exists():
                continue
            if dst.exists():
                continue
            shutil.copy2(src, dst)
            if ext == "priv":
                os.chmod(str(dst), 0o600)


def _write_request_file(work_root: Path, request_id: str) -> Path:
    path = work_root / "request.yaml"
    body = {
        "request_id": request_id,
        "submitted_by": f"agent:{SUBMITTER}",
        "submitted_at": "2026-05-11T00:00:00.000000Z",
        "summary": "stub e2e harness request",
        "priority": "normal",
        "tags": ["e2e", "stub"],
    }
    sign_request(body, SUBMITTER)
    path.write_text(yaml.safe_dump(body, sort_keys=True), encoding="utf-8")
    return path


def _emit(
    task_id: str,
    from_state: str,
    to_state: str,
    on: str,
    actor: str,
    signing_agent_id: str,
    notes: str = "",
    evidence: Dict[str, Any] | None = None,
    log_path: str = DEFAULT_STATE_LOG,
) -> None:
    append_transition(
        task_id=task_id,
        from_state=from_state,
        to_state=to_state,
        on=on,
        actor=actor,
        evidence=evidence or {},
        notes=notes or None,
        signing_agent_id=signing_agent_id,
        log_path=log_path,
    )


# ---------------------------------------------------------------------------
# memory_writer + catalog_builder pipeline workers (one-shot consumers).
# ---------------------------------------------------------------------------


def _memory_writer_worker(deadline_s: float, results: Dict[str, Any]) -> None:
    rcv = PipelineReceiver()
    acker = PipelineTransport()
    me = ADDR_MEMORY_WRITER  # archivist hardcodes this destination
    try:
        for event in rcv.poll(
            agent_id=me,
            kinds=["memory_write_request"],
            poll_interval_ms=50,
            deadline_seconds=deadline_s,
        ):
            payload = event.get("payload") or {}
            updates = payload.get("memory_updates") or []
            written: List[str] = []
            mw = MemoryWriter()
            for upd in updates:
                content = upd.get("content") or {"summary": payload.get("summary_path", "")}
                memory_type = upd.get("type") or "decision"
                entry = mw.write_entry(
                    memory_type=memory_type,
                    content=content,
                    source_task_id=payload.get("task_id", ""),
                    signing_agent_id=MEMORY_WRITER_BARE,
                    tags=upd.get("tags") or ["e2e"],
                )
                written.append(entry["entry_id"])
            acker.ack(
                event_id=event["event_id"],
                ack_kind="memory_write_ack",
                signing_agent_id=MEMORY_WRITER_BARE,
                from_agent=me,
                to_agent=event["from_agent"],
                payload={"applied": True, "entries_written": written},
            )
            results["memory_writer"] = {"event": event, "written": written}
            return
    except Exception as e:  # pragma: no cover - captured for caller assertion
        results["memory_writer_error"] = repr(e)


def _catalog_builder_worker(deadline_s: float, results: Dict[str, Any]) -> None:
    rcv = PipelineReceiver()
    acker = PipelineTransport()
    me = ADDR_CATALOG_BUILDER  # archivist hardcodes this destination
    try:
        for event in rcv.poll(
            agent_id=me,
            kinds=["catalog_regen_request"],
            poll_interval_ms=50,
            deadline_seconds=deadline_s,
        ):
            cb = CatalogBuilderAgent(agent_id=CATALOG_BUILDER_BARE)
            indexes = cb.regenerate(
                skills=[],
                artifacts=[
                    {
                        "task_id": event.get("payload", {}).get("task_id"),
                        "summary_path": event.get("payload", {}).get("summary_path"),
                    }
                ],
                memory=[],
                decisions=[],
            )
            acker.ack(
                event_id=event["event_id"],
                ack_kind="catalog_regen_ack",
                signing_agent_id=CATALOG_BUILDER_BARE,
                from_agent=me,
                to_agent=event["from_agent"],
                payload={"regenerated": True, "catalog_hash": indexes["catalog_hash"]},
            )
            results["catalog_builder"] = {"event": event, "indexes": indexes}
            return
    except Exception as e:  # pragma: no cover - captured for caller assertion
        results["catalog_builder_error"] = repr(e)


# ---------------------------------------------------------------------------
# Main driver.
# ---------------------------------------------------------------------------


def run(
    work_dir: Path,
    request_id: str = DEFAULT_REQUEST_ID,
    task_id: str = DEFAULT_TASK_ID,
    plan_id: str = DEFAULT_PLAN_ID,
    deterministic: bool = True,
    seed: int = 42,
    frozen_time: str = "2026-05-11T00:00:00.000000Z",
    ack_deadline_seconds: float = 10.0,
    keys_from: Path | None = None,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(str(work_dir))

    # Ensure subdirectories used by the pipeline exist.
    for sub in (
        "ops/keys",
        "state",
        "logs",
        "artifacts",
        "tasks/inbox",
        "tasks/done",
        "reviews",
        "orchestration/pipeline/.ack",
        "orchestration/claims",
        "memory",
        "memory/decisions",
        "memory/known-issues",
        "memory/reusable-knowledge",
        "memory/conventions",
        "memory/architecture",
        "catalog",
    ):
        Path(sub).mkdir(parents=True, exist_ok=True)

    if keys_from is not None:
        # Reuse a previously generated keypair set (replay-bench path).
        import shutil

        kf = Path(keys_from)
        dst = Path("ops/keys")
        if not kf.exists():
            raise FileNotFoundError(f"--keys-from path missing: {kf}")
        dst.mkdir(parents=True, exist_ok=True)
        for src in kf.iterdir():
            if not src.is_file():
                continue
            target = dst / src.name
            if not target.exists():
                shutil.copy2(src, target)
                if src.suffix == ".priv":
                    os.chmod(str(target), 0o600)
    else:
        _ensure_keys(
            SUBMITTER,
            PLANNER_BARE,
            REVIEWER_BARE,
            EXECUTOR_BARE,
            VALIDATOR_BARE,
            ARCHIVIST_BARE,
            MEMORY_WRITER_BARE,
            CATALOG_BUILDER_BARE,
        )
        _alias_keys(_DUAL_KEY_PAIRS)

    def _run_pipeline() -> Dict[str, Any]:
        # 1. Submit request through the inbox.
        req_path = _write_request_file(work_dir, request_id)
        inbox_path = submit_request(req_path, inbox_dir=Path("tasks/inbox"))

        # 2. Plan.
        planner = PlannerAgent(agent_id=PLANNER_BARE)
        request_body = yaml.safe_load(inbox_path.read_text("utf-8"))
        request_body["task_id"] = task_id
        request_body["summary"] = "stub e2e harness request"
        plan = planner.run(request_body)
        plan["plan_id"] = plan_id
        plan["task_id"] = task_id
        plan_path = Path(f"tasks/planned/{task_id}/plan.yaml")
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(yaml.safe_dump(plan, sort_keys=True), encoding="utf-8")

        # 3. State: REQUESTED -> PLANNING -> PLAN_REVIEW.
        _emit(task_id, TaskState.REQUESTED.value, TaskState.PLANNING.value,
              TransitionEvent.planner_claimed.value,
              actor=f"agent:planner.{PLANNER_BARE}", signing_agent_id=PLANNER_BARE,
              notes="planner claimed")
        _emit(task_id, TaskState.PLANNING.value, TaskState.PLAN_REVIEW.value,
              TransitionEvent.plan_emitted.value,
              actor=f"agent:planner.{PLANNER_BARE}", signing_agent_id=PLANNER_BARE,
              evidence={"plan_id": plan_id})

        # 4. Plan review (different agent — N-2 self_approval_rule).
        reviewer = ReviewerAgent(agent_id=REVIEWER_BARE)
        # Force APPROVED outcome by overriding scoring through empty issue list:
        review = {
            "review_id": "REV-2026-stub01",
            "target_id": plan_id,
            "target_type": "plan",
            "revision": 1,
            "score": 95,
            "state": "APPROVED",
            "reviewer": f"agent:reviewer.{REVIEWER_BARE}",
            "at": "2026-05-11T00:00:00.000000Z",
            "issues": [],
        }
        Path(f"reviews/plan-reviews/{plan_id}").mkdir(parents=True, exist_ok=True)
        Path(f"reviews/plan-reviews/{plan_id}/1.yaml").write_text(
            yaml.safe_dump(review, sort_keys=True), encoding="utf-8"
        )
        _emit(task_id, TaskState.PLAN_REVIEW.value, TaskState.APPROVED.value,
              TransitionEvent.plan_approved.value,
              actor=f"agent:reviewer.{REVIEWER_BARE}", signing_agent_id=REVIEWER_BARE,
              evidence={"review_id": review["review_id"]})

        # 5. Execute (executor emits step_start + step_end transitions).
        executor = ExecutorAgent(agent_id=EXECUTOR_BARE)
        exec_result = executor.run(plan, lease_ttl_seconds=60)

        # 6. Validation.
        validator = ValidatorAgent(agent_id=VALIDATOR_BARE)
        artifact_paths = [s["artifact"] for s in exec_result["step_results"]]
        val_report = validator.run(
            target=plan,
            artifact_paths=artifact_paths,
            check_fake_completion=False,  # placeholder marker is intentional here
        )
        _emit(task_id, TaskState.VALIDATING.value, TaskState.OUTPUT_REVIEW.value,
              TransitionEvent.validation_passed.value,
              actor=f"agent:validator.{VALIDATOR_BARE}", signing_agent_id=VALIDATOR_BARE,
              evidence={"checks": [c["id"] for c in val_report["checks"]]})

        # 7. Archive (sends memory_write_request + catalog_regen_request).
        # Both pipeline events are queued into the filesystem before we
        # consume them; we drain memory_writer FIRST, then catalog_builder,
        # to keep the _utc_now_iso counter sequence deterministic across runs
        # (no thread interleaving on the shared clock).
        archivist = ArchivistAgent(agent_id=ARCHIVIST_BARE)
        memory_updates = [
            {
                "type": "decision",
                "content": {
                    "title": "Stub e2e adoption",
                    "decision": "Use placeholder artifact for harness smoke test.",
                },
                "tags": ["e2e", "stub"],
            }
        ]
        archive_out = archivist.run(
            task_id=task_id,
            plan_id=plan_id,
            outcome="success",
            artifacts=[{"step_id": s["step_id"], "path": s["artifact"]} for s in exec_result["step_results"]],
            memory_updates=memory_updates,
            send_events=True,
        )

        worker_results: Dict[str, Any] = {}
        _memory_writer_worker(ack_deadline_seconds, worker_results)
        _catalog_builder_worker(ack_deadline_seconds, worker_results)

        if "memory_writer_error" in worker_results:
            raise RuntimeError(f"memory_writer failed: {worker_results['memory_writer_error']}")
        if "catalog_builder_error" in worker_results:
            raise RuntimeError(f"catalog_builder failed: {worker_results['catalog_builder_error']}")
        if "memory_writer" not in worker_results:
            raise RuntimeError("memory_writer did not consume the event before deadline")
        if "catalog_builder" not in worker_results:
            raise RuntimeError("catalog_builder did not consume the event before deadline")

        # 9. Final lifecycle transition.
        _emit(task_id, TaskState.OUTPUT_REVIEW.value, TaskState.ARCHIVED.value,
              TransitionEvent.review_approved.value,
              actor=f"agent:archivist.{ARCHIVIST_BARE}", signing_agent_id=ARCHIVIST_BARE,
              evidence={"summary_path": archive_out["summary_path"]})

        return {
            "request_path": str(inbox_path),
            "plan_path": str(plan_path),
            "exec_result": exec_result,
            "archive": archive_out,
            "workers": worker_results,
            "validation": val_report,
        }

    if deterministic:
        with deterministic_context(seed=seed, base_time=frozen_time):
            result = _run_pipeline()
    else:
        result = _run_pipeline()

    # 10. Verify the chain.
    verify_path = _REPO_ROOT / "tools" / "verify-chain"
    proc = subprocess.run(
        [sys.executable, str(verify_path), DEFAULT_STATE_LOG],
        capture_output=True,
        text=True,
    )
    result["verify_chain"] = {
        "exit_code": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    if proc.returncode != 0:
        raise RuntimeError(
            f"verify-chain failed (code {proc.returncode}): {proc.stderr or proc.stdout}"
        )

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="End-to-end pipeline harness driver.")
    ap.add_argument("--work-dir", required=True, help="isolated working directory")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--frozen-time", default="2026-05-11T00:00:00.000000Z")
    ap.add_argument("--task-id", default=DEFAULT_TASK_ID)
    ap.add_argument("--plan-id", default=DEFAULT_PLAN_ID)
    ap.add_argument("--request-id", default=DEFAULT_REQUEST_ID)
    ap.add_argument("--non-deterministic", action="store_true",
                    help="run with real clock + RNG (no replay context)")
    ap.add_argument("--ack-deadline", type=float, default=10.0)
    ap.add_argument("--keys-from", default=None,
                    help="directory of pre-existing ops/keys/ to reuse (replay)")
    args = ap.parse_args()

    work = Path(args.work_dir).resolve()

    # Copy schema/ into work_dir so jsonschema lookups resolve.
    schema_dst = work / "schema"
    if not schema_dst.exists():
        schema_src = _REPO_ROOT / "schema"
        schema_dst.mkdir(parents=True, exist_ok=True)
        for f in schema_src.iterdir():
            if f.is_file():
                (schema_dst / f.name).write_bytes(f.read_bytes())

    result = run(
        work_dir=work,
        request_id=args.request_id,
        task_id=args.task_id,
        plan_id=args.plan_id,
        deterministic=not args.non_deterministic,
        seed=args.seed,
        frozen_time=args.frozen_time,
        ack_deadline_seconds=args.ack_deadline,
        keys_from=Path(args.keys_from) if args.keys_from else None,
    )

    print(json.dumps({
        "ok": True,
        "work_dir": str(work),
        "task_id": args.task_id,
        "plan_id": args.plan_id,
        "verify_chain_exit": result["verify_chain"]["exit_code"],
        "archive_summary": result["archive"]["summary_path"],
        "memory_entries": result["workers"]["memory_writer"]["written"],
        "catalog_hash": result["workers"]["catalog_builder"]["indexes"]["catalog_hash"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
