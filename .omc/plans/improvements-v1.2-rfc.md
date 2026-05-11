# Engineering Review — Non-Blocking Improvements (v1.2 RFC)

```yaml
rfc_id: SKILLS-REPO-IMPROVEMENTS-v1.2
parent_plan: .omc/plans/ai-skills-repository-system-design.md
parent_plan_version: 1.1.0
target_version: 1.2.0
status: ready_for_implementation
classification: non_blocking_improvements
review_origin: critic_re_review (verdict=REVISE)
created: 2026-05-11
items: [I-1, I-2, I-3, I-4, I-5]
```

> **Scope**: Five non-blocking improvements raised by the v1.1.0 critic re-review. None of these block the design's central thesis. All five are scoped for inclusion in v1.2.0 alongside the seven blocking defects N-1 through N-7.

---

## I-1 — Signature Verification Bottleneck Target

### Severity
Improvement

### Area
- `Section 13 — Scaling Strategy` (`bottleneck_targets` block)
- `Section 16 — Security Model` (signing surface)
- `ops/ci.yaml` (benchmark job)
- `tools/sig-verify-bench` (new harness)

### Current Issue
Section 13's `bottleneck_targets` enumerates lock-acquire, JSONL-append, catalog-regen, state-chain-verify, and archivist-pass latencies, but omits the cost of verifying ed25519 signatures on the four signed artifact classes introduced by Section 16.2 (state-transition lines, lock files, memory entries, skill releases). At catalog regeneration time the `catalog_builder` agent reads every active skill and every memory entry; each load triggers a signature verification (Section 16.5 load-time verification, Section 16.2 verification rule). With 1000 skills and 50000 memory entries, signature work dominates regeneration latency. Without a published SLO, this cost is invisible to operators and CI cannot fail a regression.

### Technical Risk
- **Silent regression**: A skill/release that increases signature density (e.g., adding co-signatures or rotating to a slower curve) ships without a CI signal.
- **Capacity miscalculation**: Section 13 promises that catalog regeneration at 10k tasks completes within `target: 60s, hard_max: 300s`. That target excludes signature verification, so the hard_max is unenforceable.
- **Operational opacity**: Operators cannot answer "why is regen suddenly slow" because no metric isolates signature work.
- **Conflicting with M-5 backend-choice logic**: Coordinator backend selection (FS / SQLite / Postgres / etcd) depends on agent count, but no equivalent signal exists for cryptographic load.

### Recommendation
1. Add a new bottleneck row:
   ```yaml
   - {component: signature_verify_seconds_per_1k_entries,
      target: 1.5,
      hard_max: 5.0,
      measurement: "ed25519 verify over a fixed corpus of 1000 entries with cold-cache"}
   ```
2. Add a second row for hot-cache to capture the practical case after `catalog_builder` warms the pubkey cache:
   ```yaml
   - {component: signature_verify_seconds_per_1k_entries_hot_cache,
      target: 0.3,
      hard_max: 1.0}
   ```
3. Add a third row covering full regen: `catalog_regen_seconds_at_10k_tasks_including_signatures: {target: 90, hard_max: 360}` and supersede the existing un-prefixed target.

### Implementation Notes
- The verification implementation MUST use a constant-time ed25519 library (`libsodium` / `dalek`) — variable-time verifiers leak key bits via timing.
- Public key cache lives in `ops/keys/.cache/` populated at agent startup; cache invalidation on key rotation event (Section 16.2). Cache hit ratio should be observable.
- Bench fixture lives at `tools/sig-verify-bench/corpus/`; fixed seed, fixed 1000-entry size, regenerated only on key-schema bump.
- Bench harness invocation: `tools/sig-verify-bench --cold|--hot --count 1000 --out reports/sig-bench/<ts>.json`.

### Validation Criteria
- CI job `bench-sig-verify` runs `tools/sig-verify-bench` on every PR touching `schema/`, `tools/sig-verify/`, or `ops/keys/`.
- CI fails when `report.cold_p99_seconds_per_1k > hard_max_cold` or `report.hot_p99_seconds_per_1k > hard_max_hot`.
- Catalog regen end-to-end timing emitted to `logs/audit/<date>.jsonl` with a `signature_verify_seconds` field for ops dashboard correlation.
- Reviewers verify the new rows are present and the catalog-regen row supersession is reflected in the parent plan's changelog.

### Expected Outcome
- Capacity planning becomes deterministic — operators can compute "skills × verify_p99 + memory × verify_p99 = regen budget".
- Catalog-regen SLO becomes enforceable in CI rather than aspirational in prose.
- Future migrations (e.g., post-quantum signatures) gate on a measured regression rather than reviewer intuition.

---

## I-2 — Explicit Schemas for `validation.yaml` and `routing.yaml`

### Severity
Improvement

### Area
- `schema/validation.schema.json` (new)
- `schema/routing.schema.json` (new)
- `Section 1 — Repository Structure` (tree)
- `Section 2.1 — skill.schema.json` (`validators` array referencing per-skill `validation.yaml`)
- `Section 6.1 — Orchestration` (`routing.yaml` consumed by orchestrator routing)
- `Section 10 — Multi-Agent System` (`orchestrator.inputs` references)
- `ops/ci.yaml` (new lint jobs)

### Current Issue
`skills/<skill_id>/validation.yaml` is mentioned as a required file in the skill creation framework (Section 14) and referenced by validators in `skill.schema.json`, but its own contract is not specified — no `$id`, no `required` fields, no enum constraints on validator types. The same applies to `orchestration/routing.yaml`: Section 6.1 names it as the routing source, lists "by_skill_ref + by_tag + by_model_hint" as matching rules, but never defines the schema. Both files are free-form YAML, which violates Rule 1 (machine-readable first) and Rule 6 (agents must never guess) of the parent plan.

### Technical Risk
- **Silent contract drift**: Two implementers will produce mutually incompatible validation/routing files; the orchestrator and validator agents will accept one and reject the other.
- **Hidden inference**: Agents loading `validation.yaml` must "figure out" field meanings; this is precisely the AP-3 (silent_inference) anti-pattern flagged in Section 15.1.
- **Untestable**: AC-003 (`ajv validate -s schema/skill.schema.json`) verifies the skill envelope but cannot reach into a free-form `validation.yaml`; coverage gap.
- **Coupling leak**: Routing matchers tied to `model_hint` create a coupling between orchestrator code and the skill schema's enum; without a schema, an enum change in `skill.schema.json` silently breaks routing.
- **Audit gap**: Reviewer cannot determine whether a validation rule is well-formed before it runs and fails.

### Recommendation

1. Add `schema/validation.schema.json` with the contract below:
   ```yaml
   $schema: https://json-schema.org/draft/2020-12/schema
   $id: schema/validation.schema.json
   type: object
   required: [skill_id, schema_version, validators, thresholds]
   properties:
     skill_id: {type: string, pattern: "^[A-Z][A-Z0-9_]{2,31}$"}
     schema_version: {type: string, pattern: "^\\d+\\.\\d+\\.\\d+$"}
     validators:
       type: array
       minItems: 1
       items:
         type: object
         required: [id, type, target, severity_on_fail]
         properties:
           id: {type: string, pattern: "^V-[A-Z0-9_-]+$"}
           type: {enum: [schema, regex, command, agent_review, golden_diff, hash_match]}
           target: {type: string}                  # output name from skill.interface.outputs
           params: {type: object}
           severity_on_fail: {enum: [info, low, medium, high, critical]}
           timeout_seconds: {type: integer, minimum: 1, maximum: 600}
           retry_on_transient: {type: boolean, default: false}
     thresholds:
       type: object
       required: [min_pass_rate, max_severity_allowed]
       properties:
         min_pass_rate: {type: number, minimum: 0, maximum: 1}
         max_severity_allowed: {enum: [info, low, medium]}
         block_on_validator_ids: {type: array, items: {type: string}}
   ```

2. Add `schema/routing.schema.json` with the contract below:
   ```yaml
   $schema: https://json-schema.org/draft/2020-12/schema
   $id: schema/routing.schema.json
   type: object
   required: [schema_version, default_route, routes]
   properties:
     schema_version: {type: string, pattern: "^\\d+\\.\\d+\\.\\d+$"}
     default_route:
       type: object
       required: [agent_role]
       properties:
         agent_role: {enum: [planner, reviewer, executor, validator, archivist, memory_writer, catalog_builder, orchestrator]}
         model_hint: {enum: [haiku, sonnet, opus]}
     routes:
       type: array
       items:
         type: object
         required: [id, match, target, priority]
         properties:
           id: {type: string, pattern: "^R-[A-Z0-9_-]+$"}
           match:
             type: object
             properties:
               skill_ref: {type: string}        # exact or wildcard "PREFIX_*@*.*.*"
               tags_any: {type: array, items: {type: string}}
               tags_all: {type: array, items: {type: string}}
               model_hint: {enum: [haiku, sonnet, opus]}
               parallel_safe: {type: boolean}
           target:
             type: object
             required: [agent_role]
             properties:
               agent_role: {enum: [planner, reviewer, executor, validator, archivist, memory_writer, catalog_builder, orchestrator]}
               affinity: {type: string}        # agent_id pin (optional)
               max_concurrency: {type: integer, minimum: 1}
           priority: {type: integer, minimum: 0, maximum: 1000}
   ```

3. Add both files to the `schema/` block of Section 1's repository tree.
4. Update Section 6.1 and Section 10 references to point at the new schemas.

### Implementation Notes
- The new schemas live in `schema/` and follow the same semver discipline as the existing seven.
- Validators in `skills/<id>/validation.yaml` MUST reference output names declared in `skills/<id>/skill.yaml::interface.outputs[*].name` — add a CI cross-check.
- `routing.yaml` route priority is descending; lowest non-zero wins on ties (deterministic). Document this in the schema's `description`.
- Wildcard form for `skill_ref` in routing: `"AUTH_*@*.*.*"` matches by prefix and any version. Define glob semantics in schema description.

### Validation Criteria
- CI job `lint-validation-yaml` runs `ajv validate -s schema/validation.schema.json skills/**/validation.yaml`.
- CI job `lint-routing-yaml` runs `ajv validate -s schema/routing.schema.json orchestration/routing.yaml`.
- CI job `xref-skill-validators` confirms every `validators[*].target` resolves to a real output name in the corresponding `skill.yaml`.
- New ACs added to parent plan: `AC-012` (validation.yaml conforms) and `AC-013` (routing.yaml conforms).
- Reviewer confirms the two schemas are referenced from at least one validator/orchestrator agent prompt.

### Expected Outcome
- All previously free-form configuration becomes machine-validated, closing two of the 16 prior gap-analysis items.
- Routing changes become PR-reviewable with precise diffs and schema-enforced field shapes.
- Validator runs become predictable — a bad rule fails lint before it fails an executor mid-run.

---

## I-3 — Section 17 Glossary: Time-Bound Disambiguation

### Severity
Improvement

### Area
- `Section 17 — Glossary` (new)
- `Section 2.1 — skill.schema.json` (`max_runtime_seconds`)
- `Section 3.4 — task.schema.json` (`budget.max_wall_minutes`)
- `Section 3.6 — lock.schema.json` (`lease_ttl_seconds`)
- `Section 6.1 — Orchestration` (lease_renewal block)
- `Section 12 — Failure Recovery` (retry caps)

### Current Issue
Three time-bound fields coexist with overlapping semantics and no explicit relationship rules:

| Field | Scope | Unit | Defined in |
|---|---|---|---|
| `lease_ttl_seconds` | per lock holder | seconds | `lock.schema.json` |
| `max_runtime_seconds` | per skill execution | seconds | `skill.schema.json::execution` |
| `max_wall_minutes` | per task lifetime | minutes | `task.schema.json::budget` |

A reader implementing the orchestrator cannot determine whether `lease_ttl_seconds` must be larger or smaller than `max_runtime_seconds`, or whether `max_wall_minutes` accumulates across retries. Section 6.1's lease_renewal heuristic (`heartbeat = lease * 0.5`) is internally consistent but never tied to the other two.

### Technical Risk
- **Premature lock expiry**: If `lease_ttl_seconds < max_runtime_seconds`, the executor's lock expires mid-execution, another agent reclaims, two executors race on the same task. Section 6.1 explicitly transitions through `lease_expired_reclaim`, masking the bug.
- **Budget escape**: If `max_runtime_seconds * retries > max_wall_minutes * 60`, the task budget is silently exceeded but no agent is responsible for detecting it.
- **Reviewer ambiguity**: A reviewer flagging "vague risk" cannot distinguish "skill is slow" from "task budget is misconfigured".
- **Unit confusion**: Two `_seconds`, one `_minutes` invites off-by-60 errors in operator tooling.

### Recommendation
1. Add `Section 17 — Glossary` with explicit semantics and ordering invariants:

   ```yaml
   glossary:
     time_bounds:
       lease_ttl_seconds:
         scope: single_lock_acquisition
         unit: seconds
         renewable: true
         enforced_by: orchestrator (lease reclaim transition)
         relationship: "MUST be >= heartbeat_interval * 2 AND MUST be >= 60"
       max_runtime_seconds:
         scope: single_skill_invocation (one step_start to step_end)
         unit: seconds
         renewable: false
         enforced_by: executor (SIGTERM at deadline, SIGKILL at deadline + 5s)
         relationship: "MUST be <= lease_ttl_seconds - 30 (so the lease outlives the step)"
       max_wall_minutes:
         scope: task_lifetime (REQUESTED through ARCHIVED|FAILED|CANCELLED)
         unit: minutes
         renewable: false
         enforced_by: orchestrator (transitions task to FAILED with reason=budget_exceeded)
         relationship: "MUST be >= sum(steps[*].estimated_minutes) AND MUST be > max_runtime_seconds / 60"
     enforcement_order:
       - "1. max_runtime_seconds (per step)"
       - "2. lease_ttl_seconds (per claim, renewed)"
       - "3. max_wall_minutes (per task, including retries and blocked time)"
     reserved_terms:
       - "deadline:  absolute timestamp computed as max(now + max_runtime_seconds)"
       - "ttl_expiry: absolute timestamp computed as claimed_at + lease_ttl_seconds"
       - "wall_deadline: absolute timestamp computed as task.created + max_wall_minutes * 60"
   ```

2. Add field-level `description:` strings to each schema referencing the glossary.
3. Add a planner-time invariant check: `plan.validate()` rejects plans where `lease_ttl_seconds < max_runtime_seconds + 30` or where `sum(steps.estimated_minutes) > task.budget.max_wall_minutes`.

### Implementation Notes
- Use seconds everywhere internally; the minute-typed `max_wall_minutes` is the only user-facing unit, kept for readability of task budgets. Multiply by 60 at parse time.
- The 30-second buffer between `lease_ttl_seconds` and `max_runtime_seconds` matches the existing Section 6.1 `expiry_policy: lock_released_after_lease_ttl_seconds + 30`.
- Section 12 retry math should reference the glossary explicitly: `total_retry_wall_seconds = sum(retries * (max_runtime_seconds + backoff_seconds))`, which MUST satisfy `<= max_wall_minutes * 60`.

### Validation Criteria
- CI job `lint-time-bounds` runs a validator that walks every approved plan and verifies the three inequalities.
- A new AC (`AC-014`) asserts: "no plan in `tasks/approved/` violates the time-bound ordering invariant".
- Reviewer prompt updated to include "time-bound ordering" in its check list.
- A counter-example fixture added to `tests/golden/invalid-plans/budget-violation/` exercises each invariant failure mode.

### Expected Outcome
- All three time bounds become unambiguous and statically checkable.
- The `lease_expired_reclaim` transition becomes a true exception path rather than a silent fallback for misconfiguration.
- Operators reading runtime alerts know exactly which budget tripped.

---

## I-4 — Supersession Chain Worked Example (Post N-7 Fix)

### Severity
Improvement

### Area
- `Section 8 — Memory System` (especially §8.2 and §8.5)
- `Section 3.5 — state-transition.schema.json` (parallel pattern)
- `tests/golden/memory-supersession/` (new fixture)

### Current Issue
The v1.1 plan's Section 8.2 declares memory updates `append_only: true, no_destructive_edits: true` AND simultaneously requires `mark old status=superseded`. The critic flagged this as N-7 (self-contradictory). The proposed v1.2 fix replaces in-place status mutation with an append-only supersession-marker entry, but the parent plan's Section 8.5 example still shows the old single-entry pattern. Implementers will copy the example and produce non-append-only writes.

### Technical Risk
- **Auditability collapse**: If implementers mutate `status`, the append-only guarantee breaks; AC-008 (`memory_writer.write() rejects in-place edits`) becomes verifiably false.
- **Chain reconstruction ambiguity**: Without a worked example, the order of operations (write new entry, then write marker, then update index) is left to implementer interpretation; race conditions during a crash mid-write are possible.
- **Diverging readers**: Reader code that walks the chain via `supersedes_id` vs reader code that filters by `status` will return different "current" entries.

### Recommendation
Add to Section 8 a fully-realized example showing the three-write sequence for the canonical supersession case (ADR-042 superseded by a v2 decision):

```yaml
# 1) Initial entry — written when the original decision is made.
entry_id: ADR-042
type: decision
content:
  title: "Adopt JWT + Redis for auth"
  context: "Latency budget required sub-200ms p99 token verification"
  decision: "Use JWT access tokens + Redis-backed refresh store"
source_task_id: TASK-2026-0001
created: 2026-05-11T12:30:00Z
status: active
supersedes_id: null
superseded_by_id: null         # mutable ONLY via supersession marker (see step 3)
tags: [auth, jwt, redis]
confidence: 0.95

---
# 2) Replacement entry — appended later when a new decision supersedes ADR-042.
entry_id: ADR-094
type: decision
content:
  title: "Migrate auth to opaque tokens"
  context: "Redis ops cost increased; opaque tokens cheaper at current scale"
  decision: "Replace JWT + Redis with opaque tokens stored in Postgres"
source_task_id: TASK-2026-0117
created: 2026-08-22T09:10:00Z
status: active
supersedes_id: ADR-042
superseded_by_id: null
tags: [auth, opaque-token, postgres]
confidence: 0.9

---
# 3) Supersession marker — appended atomically with step 2 to record the chain link.
#    Stored at memory/decisions/.supersessions/SM-2026-0094.yaml
marker_id: SM-2026-0094
type: supersession_marker
old_entry_id: ADR-042
new_entry_id: ADR-094
recorded_at: 2026-08-22T09:10:00Z
recorded_by: agent:memory_writer.core
reason: "Decision replaced; see ADR-094"
signature: ed25519:<sig>
```

Reader algorithm (also added to Section 8):
```yaml
read_current(entry_id):
  load entry
  loop:
    marker = find_marker(old_entry_id=entry.entry_id)
    if marker is null: return entry
    if marker.signature invalid: raise tampering
    entry = load(marker.new_entry_id)
  return entry
```

### Implementation Notes
- Markers live under `memory/decisions/.supersessions/`, `memory/known-issues/.supersessions/`, etc. — one supersession folder per memory type. Add these paths to Section 1's tree.
- The pair `(new entry, marker)` MUST be written transactionally via `temp + atomic rename` of a manifest file `memory/.staging/<batch_id>.batch.yaml` that names both files. On crash mid-write, archivist quarantines the batch.
- The `superseded_by_id` field on the OLD entry is computed at read time by the reader algorithm — it is NOT written. Document that the field exists in schema for historical compatibility but readers MUST ignore it in favor of the marker walk.
- For multi-step chains (ADR-042 → ADR-094 → ADR-211), each step is its own marker; the algorithm walks them in order.

### Validation Criteria
- Golden fixture `tests/golden/memory-supersession/three-step-chain/` contains three entries and two markers; reader algorithm MUST return the latest active entry.
- Adversarial fixture `tests/adversarial/memory-supersession/forged-marker/` contains a marker with an invalid signature; reader MUST raise a tampering error.
- CI job `lint-memory-append-only` walks every commit and rejects any change that modifies a non-`.staging/` memory file in place (computed via file-hash diff over time).
- AC-008 verify command updated to: `memory_writer.write() emits NO in-place edits to memory/**/*.yaml outside memory/.staging/ AND every superseded entry has a matching marker file`.

### Expected Outcome
- The append-only contract becomes implementable without contradiction.
- Reader/writer interpretations converge on a single algorithm.
- The audit trail of decision changes becomes a true linked list with cryptographic provenance.

---

## I-5 — CI Job ↔ AC-ID 1:1 Mapping in `ops/ci.yaml`

### Severity
Improvement

### Area
- `ops/ci.yaml` (new top-level `acceptance_jobs` block)
- `Section 1 — Repository Structure` (note on `ops/ci.yaml`)
- `Acceptance Criteria` block (cross-link)
- `Verification Steps` (VS-N rows)

### Current Issue
The parent plan has 13 acceptance criteria (AC-001 through AC-013 plus AC-014 from I-3) and 9 verification steps (VS-1 through VS-9). The `verify` field on each AC names a command, but those commands are not bound to specific CI jobs. Reviewers grepping CI logs cannot answer "did AC-005 pass on this PR" without manually correlating commands. Auditors cannot reproduce historical pass/fail by AC. This breaks the chain of traceability from spec to evidence.

### Technical Risk
- **Audit gap**: Compliance review asking "show me AC-009 passing for the last 90 days" requires log spelunking instead of a direct query.
- **Silent drift**: An AC's `verify` command changes but the corresponding CI job continues to run the old check; PRs go green but the AC is no longer enforced.
- **Job sprawl**: Without 1:1 binding, two CI jobs can each implement parts of an AC, and removing one silently weakens enforcement.
- **Implementation ambiguity**: New ACs added to the parent plan have no canonical place to materialize; engineers invent ad-hoc job names.

### Recommendation
1. Add an `acceptance_jobs` top-level block to `ops/ci.yaml`:
   ```yaml
   acceptance_jobs:
     - {ac_id: AC-001, job_name: ac001-task-schema-validate,        command: "ajv validate -s schema/task.schema.json tasks/**/task.yaml && ajv validate -s schema/state-transition.schema.json state/tasks.state.jsonl"}
     - {ac_id: AC-002, job_name: ac002-plan-step-pattern-validate,  command: "ajv validate -s schema/plan.schema.json tasks/**/plan.yaml"}
     - {ac_id: AC-003, job_name: ac003-skill-schema-validate,       command: "ajv validate -s schema/skill.schema.json skills/**/skill.yaml"}
     - {ac_id: AC-004, job_name: ac004-tree-structure-validate,     command: "tools/verify-tree --against ops/repository-structure.tree.lock"}
     - {ac_id: AC-005, job_name: ac005-state-machine-validate,      command: "tools/verify-state-machine --states 11 --no-unreachable"}
     - {ac_id: AC-006, job_name: ac006-plan-required-sections,      command: "tools/verify-plan-sections --required RALPLAN-DR,ADR,AC,RISK"}
     - {ac_id: AC-007, job_name: ac007-review-schema-validate,      command: "ajv validate -s schema/review.schema.json reviews/**/*.yaml"}
     - {ac_id: AC-008, job_name: ac008-memory-append-only,          command: "tools/verify-append-only memory/"}
     - {ac_id: AC-009, job_name: ac009-replay-determinism,          command: "tools/replay-bench --task-id $REPLAY_TASK --assert byte-identical"}
     - {ac_id: AC-010, job_name: ac010-state-chain-verify,          command: "tools/verify-chain state/tasks.state.jsonl"}
     - {ac_id: AC-011, job_name: ac011-lock-schema-validate,        command: "ajv validate -s schema/lock.schema.json orchestration/claims/*.lock"}
     - {ac_id: AC-012, job_name: ac012-validation-yaml-conforms,    command: "ajv validate -s schema/validation.schema.json skills/**/validation.yaml"}
     - {ac_id: AC-013, job_name: ac013-routing-yaml-conforms,       command: "ajv validate -s schema/routing.schema.json orchestration/routing.yaml"}
     - {ac_id: AC-014, job_name: ac014-time-bounds-invariant,       command: "tools/verify-time-bounds tasks/approved/**/plan.yaml"}
   ```
2. Adopt the naming convention `ac<NNN>-<short-slug>` for every job and forbid any other job from claiming to enforce an AC.
3. Add a CI meta-job `ci-self-check` that fails when the set of `ac_id` entries in `acceptance_jobs` does not equal the set of AC IDs declared in the parent plan.

### Implementation Notes
- The `command` field is canonical; `verify` text in AC rows mirrors it. A new CI lint enforces equality (`tools/verify-ac-job-binding`).
- Each job emits a structured result line: `{"ac_id": "AC-005", "status": "pass|fail", "evidence_ref": "<artifact path>"}` to `logs/audit/ci/<run_id>.jsonl`.
- The PR template adds a checkbox "AC verification table generated by `tools/render-ac-report`" linking to the structured result.
- Job names are immutable once an AC is released; renaming an AC requires a migration entry in `schema/_v<n>/` per Section 15.1 AP-6.

### Validation Criteria
- CI job `ci-self-check` passes ONLY when:
  - `set(acceptance_jobs[*].ac_id) == set(parent_plan.acceptance_criteria[*].id)`
  - Every `acceptance_jobs[*].command` equals the corresponding `acceptance_criteria[*].verify`
  - No two `acceptance_jobs` share a `job_name` or `ac_id`
- Audit query `grep '"ac_id":"AC-009"' logs/audit/ci/*.jsonl | jq .status` returns a chronological pass/fail trace.
- The reviewer prompt update (Section 5.1) adds: "verify every new AC has a corresponding `ac_id` entry in `ops/ci.yaml`".
- A new section in the parent plan's verification block (VS-10) asserts: "every AC has exactly one bound CI job and one structured result line per run".

### Expected Outcome
- Traceability from spec to evidence is mechanical and queryable.
- Audit, compliance, and security reviews can pull AC histories without log forensics.
- AC additions enforce a single canonical CI job, removing job sprawl.
- New contributors discover the verification surface by reading one block.

---

# A. Cross-Item Dependency Analysis

```yaml
dependency_graph:
  nodes: [I-1, I-2, I-3, I-4, I-5]
  edges:
    - from: I-2
      to: I-5
      type: data
      rationale: "AC-012 and AC-013 (new in I-2) MUST be reflected in ops/ci.yaml acceptance_jobs block defined by I-5."
    - from: I-3
      to: I-5
      type: data
      rationale: "AC-014 (new in I-3) MUST be added to ops/ci.yaml acceptance_jobs block defined by I-5."
    - from: I-4
      to: I-5
      type: data
      rationale: "Strengthened AC-008 verify command (from I-4) MUST be reflected in ac008 job command in I-5."
    - from: I-1
      to: I-5
      type: data
      rationale: "Signature verify bench (I-1) produces a CI job; ensure it is registered alongside acceptance_jobs even though it does not bind to an AC."
    - from: I-4
      to: I-2
      type: ordering
      rationale: "memory_writer.write() validates via validation.schema.json patterns; if I-2 lands first, I-4 inherits the validator."
    - from: I-3
      to: I-2
      type: ordering
      rationale: "I-3 adds AC-014 enforced by tools/verify-time-bounds, which consumes validation.yaml severity_on_fail field defined in I-2."
implementation_conflicts:
  - id: CFLT-1
    items: [I-2, I-5]
    description: "Both touch ops/ci.yaml. I-5 adds the acceptance_jobs block; I-2 adds lint jobs (lint-validation-yaml, lint-routing-yaml, xref-skill-validators). Conflict resolved by ordering — land I-2 first, then I-5 picks up AC-012/AC-013 in the same file."
    resolution: "Merge in order: I-2 → I-3 → I-4 → I-5; I-1 may land in parallel since it touches a different ops/ci.yaml subsection."
  - id: CFLT-2
    items: [I-4, parent_plan_N-7]
    description: "I-4 depends on the N-7 blocking fix (replace status mutation with marker entry). I-4 cannot land before N-7 closes."
    resolution: "Gate I-4 on N-7 closure verified in v1.2 critic re-review."
  - id: CFLT-3
    items: [I-3, parent_plan_section_3]
    description: "I-3 requires planner-time invariant checks; planner skill is one of the first bootstrap skills. If the planner ships before I-3, the invariant must be added as a follow-up CHANGELOG entry."
    resolution: "Land I-3 schemas (glossary + field descriptions) before the planner skill is released to active status."
```

# B. Suggested Priority Order

```yaml
priority_order:
  implement_immediately:
    - I-2  # Schema gap closes a Rule-1 violation; blocks any new free-form config addition
    - I-3  # Time-bound ambiguity is a correctness issue, not a polish item
  implement_before_release:
    - I-4  # Required to fully close the N-7 contradiction in v1.2
    - I-5  # Required to make AC verification mechanically auditable
  implement_during_hardening:
    - I-1  # Important once signature verification is wired up to catalog regen
  optional_cleanup:
    - none
rationale:
  - I-2 raised first because every later item references a schema it introduces.
  - I-3 raised early because the planner skill ships in the first cohort and depends on the glossary semantics.
  - I-4 sequenced after the blocking N-7 fix is merged.
  - I-5 sequenced last among "before release" so it can pick up every new AC introduced by earlier items in one commit.
  - I-1 deferred to hardening because it requires the signature pipeline to be present, which is itself work scheduled after the bootstrap skills land.
```

# C. Suggested CI / Validation Hooks

```yaml
ci_hooks:
  schema_validation:
    - id: ci-schema-validation-yaml
      runs_on: [push, pull_request]
      command: ajv validate -s schema/validation.schema.json skills/**/validation.yaml
      blocks_merge: true
      source: I-2
    - id: ci-schema-routing-yaml
      runs_on: [push, pull_request]
      command: ajv validate -s schema/routing.schema.json orchestration/routing.yaml
      blocks_merge: true
      source: I-2
    - id: ci-schema-all
      runs_on: [push, pull_request]
      command: tools/validate-all-schemas --strict
      blocks_merge: true
      source: I-2 + I-5 self-check
  spec_consistency:
    - id: ci-xref-skill-validators
      runs_on: [push, pull_request]
      command: tools/xref-validators --skills skills/ --schema schema/skill.schema.json
      blocks_merge: true
      source: I-2
    - id: ci-self-check-ac-job-binding
      runs_on: [push, pull_request]
      command: tools/verify-ac-job-binding ops/ci.yaml ./plans/ai-skills-repository-system-design.md
      blocks_merge: true
      source: I-5
    - id: ci-self-check-time-bounds
      runs_on: [push, pull_request]
      command: tools/verify-time-bounds tasks/approved/**/plan.yaml
      blocks_merge: true
      source: I-3
  naming_validation:
    - id: ci-lint-job-names
      runs_on: [push, pull_request]
      command: tools/lint-ci-job-names --pattern '^ac\\d{3}-[a-z][a-z0-9-]+$' ops/ci.yaml
      blocks_merge: true
      source: I-5
  spec_consistency_memory:
    - id: ci-memory-append-only
      runs_on: [push, pull_request]
      command: tools/verify-append-only memory/
      blocks_merge: true
      source: I-4
    - id: ci-memory-supersession-chain
      runs_on: [push, pull_request]
      command: tools/verify-supersession-chains memory/
      blocks_merge: true
      source: I-4
  performance_benchmark:
    - id: bench-sig-verify
      runs_on: [pull_request_when_schema_or_keys_change, nightly]
      command: tools/sig-verify-bench --cold --hot --count 1000 --out reports/sig-bench/$BUILD_ID.json
      blocks_merge_on: regression_vs_target
      source: I-1
    - id: bench-catalog-regen
      runs_on: [nightly]
      command: tools/catalog-regen-bench --tasks 10000 --out reports/catalog-bench/$BUILD_ID.json
      blocks_merge_on: regression_vs_target
      source: I-1
audit_reporting:
  - id: ac-evidence-report
    invocation: tools/render-ac-report
    output: reports/ac/<run_id>/index.html
    contents: "For each AC: status, evidence_ref, last 30 runs, owner"
    source: I-5
```

---

```yaml
rfc_changelog:
  - {version: 1.2.0-rfc-draft, change: "Expanded I-1..I-5 into RFC format", at: 2026-05-11}
acceptance_for_inclusion_in_v1_2:
  - I-1: deferred to hardening, CI job stub may land alongside v1.2
  - I-2: included in v1.2 (mandatory)
  - I-3: included in v1.2 (mandatory)
  - I-4: included in v1.2 (gated on N-7 closure)
  - I-5: included in v1.2 (mandatory)
```
