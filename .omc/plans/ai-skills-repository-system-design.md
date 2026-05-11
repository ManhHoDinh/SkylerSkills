# AI Skills Repository — System Design Plan

```yaml
plan_id: SKILLS-REPO-001
plan_type: system_design
status: revised
version: 1.1.0
created: 2026-05-11
revised: 2026-05-11
target_audience: autonomous_ai_agents
deployment_scope_assumed: single_tenant_local   # multi_tenant requires SECTION 16 promotions to CRITICAL
replay_mode_in_v1: true                          # mandates prompt_hash + model_version pinning
optimization_targets:
  - determinism
  - modularity
  - explicitness
  - maintainability
  - agent_readability
  - scalability
  - reusability
  - low_hallucination_risk
```

---

## Requirements Summary

```yaml
goal: Production-grade reusable AI Skills Repository for multi-agent execution.
constraints:
  - machine_readable_first
  - no_implicit_dependencies
  - single_responsibility_per_file
  - reusable_outputs
  - no_silent_inference
deliverables:
  - repository_architecture
  - skill_schema_v1
  - task_lifecycle_state_machine
  - planning_prompt_and_schema
  - plan_review_system
  - execution_orchestrator
  - output_review_system
  - memory_system
  - reusable_templates
  - multi_agent_role_definitions
  - context_optimization_strategy
  - failure_recovery_strategy
  - scaling_strategy
  - skill_creation_framework
  - best_practices
```

## Acceptance Criteria

```yaml
criteria:
  - id: AC-001
    statement: Every task entity validates against schema/task.schema.json (lifecycle wrapper) and every state transition validates against schema/state-transition.schema.json.
    testable: true
    verify: "ajv validate -s schema/task.schema.json tasks/**/task.yaml && ajv validate -s schema/state-transition.schema.json state/tasks.state.jsonl"
  - id: AC-002
    statement: All step dependencies match the pattern ^STEP-\d{3,}$; all skill references match ^[A-Z][A-Z0-9_]{2,31}@\d+\.\d+\.\d+$.
    testable: true
    verify: "ajv validate -s schema/plan.schema.json tasks/**/plan.yaml"
  - id: AC-003
    statement: Skill schema validates against jsonschema draft-2020-12.
    testable: true
    verify: "ajv validate -s schema/skill.schema.json skills/**/skill.yaml"
  - id: AC-004
    statement: Repository tree contains exactly 13 top-level folders and 3 top-level files isolated by responsibility (see folder_responsibility_map).
    testable: true
    verify: "tools/verify-tree --against ops/repository-structure.tree.lock"
  - id: AC-005
    statement: Task lifecycle has 11 states with explicit transitions, no orphan states, no cycles outside the documented retry/reclaim edges.
    testable: true
    verify: "tools/verify-state-machine --states 11 --no-unreachable"
  - id: AC-006
    statement: Plan output contains ADR + RALPLAN-DR + acceptance criteria + risk register.
    testable: true
    verify: "tools/verify-plan-sections --required RALPLAN-DR,ADR,AC,RISK"
  - id: AC-007
    statement: Review system emits structured verdict with score, severity-tagged issues, approval state.
    testable: true
    verify: "ajv validate -s schema/review.schema.json reviews/**/*.yaml"
  - id: AC-008
    statement: Memory updates are append-only with conflict resolution policy enforced by the memory_writer agent (Section 10).
    testable: true
    verify: "tools/verify-append-only memory/ && tools/verify-supersession-chains memory/"
  - id: AC-009
    statement: All skill executions emit prompt_hash and model_version in their execution-log step_start entry, enabling deterministic replay.
    testable: true
    verify: "tools/replay-bench --task-id $REPLAY_TASK --assert byte-identical"
  - id: AC-010
    statement: State JSONL is hash-chained; each entry contains prev_hash referencing the sha256 of the previous line.
    testable: true
    verify: "tools/verify-chain state/tasks.state.jsonl"
  - id: AC-011
    statement: Lock files use atomic create-or-fail (O_CREAT|O_EXCL) and contain a renewable lease with sha256-signed agent identity.
    testable: true
    verify: "ajv validate -s schema/lock.schema.json orchestration/claims/*.lock"
  - id: AC-012
    statement: Every skill validation.yaml validates against schema/validation.schema.json with all validator targets resolving to a real skill output.
    testable: true
    verify: "ajv validate -s schema/validation.schema.json skills/**/validation.yaml"
  - id: AC-013
    statement: orchestration/routing.yaml validates against schema/routing.schema.json with descending priorities and unique route ids.
    testable: true
    verify: "ajv validate -s schema/routing.schema.json orchestration/routing.yaml"
  - id: AC-014
    statement: Every approved plan satisfies the three time-bound invariants from section 17 (lease_ttl_seconds covers max_runtime_seconds; sum of step estimated_minutes within max_wall_minutes).
    testable: true
    verify: "tools/verify-time-bounds tasks/approved/**/plan.yaml"
```

---

# SECTION 1 — REPOSITORY STRUCTURE

```text
ai-skills-repo/
├── README.md
├── VERSION                                # semver of the repo standard
├── .repo-meta.yaml                        # schema_version, conventions hash
├── schema/                                # CANONICAL machine-readable contracts (versioned via _v<n>/ on bump)
│   ├── skill.schema.json
│   ├── task.schema.json                   # Section 3.4
│   ├── plan.schema.json
│   ├── review.schema.json
│   ├── execution-log.schema.json
│   ├── artifact-manifest.schema.json
│   ├── memory-entry.schema.json
│   ├── state-transition.schema.json       # Section 3.5
│   ├── lock.schema.json                   # Section 3.6
│   ├── request.schema.json                # validates tasks/inbox/*/request.yaml
│   ├── adr.schema.json                    # ADR records in memory/decisions/
│   ├── changelog.schema.json              # per-skill CHANGELOG.md entries
│   └── _v<n>/                             # frozen prior schema versions, retained per ops/retention.yaml
├── skills/                                # one folder per skill, single responsibility
│   └── <skill-id>/                        # e.g. AUTH-MODULE
│       ├── skill.yaml                     # metadata + interface
│       ├── prompt.md                      # execution prompt (frozen)
│       ├── validation.yaml                # validators + thresholds
│       ├── dependencies.yaml              # explicit IDs only
│       ├── examples/
│       │   ├── input.example.yaml
│       │   └── output.example.yaml
│       ├── tests/
│       │   ├── golden/                    # frozen golden outputs
│       │   └── adversarial/               # red-team inputs
│       ├── CHANGELOG.md
│       └── README.md                      # human onboarding (optional)
├── templates/                             # reusable prompt + doc fragments
│   ├── task-request.template.yaml
│   ├── plan.template.md
│   ├── review.template.yaml
│   ├── execution-log.template.yaml
│   ├── output-bundle.template.yaml
│   ├── reusable-asset.template.yaml
│   ├── blocker.template.yaml
│   └── validation-report.template.yaml
├── prompts/                               # shared system + role prompts
│   ├── system/
│   │   ├── planner.prompt.md
│   │   ├── reviewer.prompt.md
│   │   ├── executor.prompt.md
│   │   ├── validator.prompt.md
│   │   ├── archivist.prompt.md
│   │   └── orchestrator.prompt.md
│   └── fragments/
│       ├── safety.fragment.md
│       ├── no-guess.fragment.md
│       └── output-format.fragment.md
├── tasks/                                 # the work queue (mutable)
│   ├── inbox/                             # raw user requests
│   ├── planned/                           # post-planning, pre-review
│   ├── approved/                          # ready for execution
│   ├── in-progress/                       # claimed by an executor
│   ├── blocked/                           # awaiting unblock
│   ├── done/                              # terminal success
│   └── failed/                            # terminal failure
├── artifacts/                             # produced outputs (immutable, content-addressed)
│   ├── by-task/<task-id>/
│   │   ├── manifest.yaml
│   │   ├── outputs/
│   │   └── reusable/                      # extracted reusable assets
│   └── by-hash/                           # CAS pool, symlinked from by-task/
├── reviews/                               # decoupled review records
│   ├── plan-reviews/<plan-id>/<rev>.yaml
│   └── output-reviews/<task-id>/<rev>.yaml
├── logs/                                  # append-only event log
│   ├── execution/<YYYY>/<MM>/<DD>/<task-id>.jsonl
│   ├── audit/<YYYY>/<MM>/<DD>.jsonl
│   └── decisions/<YYYY>/<MM>/<DD>.jsonl
├── memory/                                # long-lived knowledge
│   ├── architecture.yaml
│   ├── decisions/                         # ADR-style records
│   │   └── ADR-<id>.yaml
│   ├── conventions.yaml
│   ├── known-issues/
│   │   └── KI-<id>.yaml
│   ├── reusable-knowledge/
│   │   └── RK-<id>.yaml
│   └── index.yaml                         # fast lookup index
├── orchestration/                         # multi-agent coordination state
│   ├── agents/<agent-id>.yaml
│   ├── claims/<task-id>.lock              # task ownership locks
│   ├── pipelines/<pipeline-id>.yaml
│   └── routing.yaml                       # task→agent routing rules
├── state/                                 # global, persistent state machine
│   ├── tasks.state.jsonl                  # append-only transitions
│   ├── checkpoints/<task-id>/<n>.yaml
│   └── locks/
├── catalog/                               # generated, read-only indices
│   ├── skills.index.yaml
│   ├── artifacts.index.yaml
│   ├── memory.index.yaml
│   └── dependency-graph.yaml
└── ops/                                   # repo-level tooling configs
    ├── ci.yaml
    ├── lint-rules.yaml
    └── retention.yaml
```

```yaml
folder_responsibility_map:
  schema/: contracts_only_no_logic
  skills/: skill_definitions_only
  templates/: reusable_fragments_only
  prompts/: role_prompts_only
  tasks/: mutable_work_queue
  artifacts/: immutable_outputs
  reviews/: review_records_only
  logs/: append_only_events
  memory/: durable_knowledge
  orchestration/: coordination_state
  state/: global_state_machine
  catalog/: generated_indices
  ops/: repo_tooling
forbidden_cross_writes:
  - artifacts/ MUST NOT be edited after creation
  - logs/ MUST NOT be rewritten (append only)
  - catalog/ MUST NOT be hand-edited (regenerated)
  - schema/ MUST NOT be edited without semver bump
```

---

# SECTION 2 — SKILL SPECIFICATION STANDARD

## 2.1 `skill.schema.json` (canonical)

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/skill.schema.json
type: object
required: [skill_id, version, metadata, interface, execution, validation, lifecycle]
properties:
  skill_id:
    type: string
    pattern: "^[A-Z][A-Z0-9_]{2,31}$"
  version:
    type: string
    pattern: "^\\d+\\.\\d+\\.\\d+$"
  metadata:
    type: object
    required: [name, summary, owner, status, tags]
    properties:
      name: {type: string}
      summary: {type: string, maxLength: 240}
      owner: {type: string}              # agent_id or team_id
      status: {enum: [draft, active, deprecated, archived]}
      tags: {type: array, items: {type: string}}
      created: {type: string, format: date-time}
      updated: {type: string, format: date-time}
  interface:
    type: object
    required: [inputs, outputs]
    properties:
      inputs:
        type: array
        items:
          type: object
          required: [name, type, required, description]
          properties:
            name: {type: string}
            type: {enum: [string, integer, boolean, object, array, ref, file]}
            required: {type: boolean}
            description: {type: string}
            schema_ref: {type: string}    # path to nested schema
            default: {}                   # any
      outputs:
        type: array
        items:
          type: object
          required: [name, type, description, artifact]
          properties:
            name: {type: string}
            type: {enum: [string, object, file, artifact_ref]}
            description: {type: string}
            artifact: {type: boolean}
            schema_ref: {type: string}
  dependencies:
    type: object
    properties:
      skills: {type: array, items: {type: string, pattern: "^[A-Z][A-Z0-9_]{2,31}@\\d+\\.\\d+\\.\\d+$"}}
      tools:  {type: array, items: {type: string}}
      memory: {type: array, items: {type: string}}   # memory entry IDs
      artifacts: {type: array, items: {type: string}} # required preexisting artifacts
  execution:
    type: object
    required: [modes, prompt_ref, prompt_hash, agent_role, model_version]
    properties:
      modes: {type: array, items: {enum: [interactive, autonomous, dry_run, replay]}}
      prompt_ref:  {type: string}                                    # e.g. "./prompt.md"
      prompt_hash: {type: string, pattern: "^sha256:[a-f0-9]{64}$"}  # MUST match sha256(prompt_ref content)
      agent_role:  {enum: [planner, reviewer, executor, validator, archivist, memory_writer, catalog_builder, orchestrator]}
      model_hint:  {enum: [haiku, sonnet, opus]}                      # family-level routing hint
      model_version: {type: string}                                  # fully-qualified model id (e.g. claude-opus-4-7), pinned for replay
      max_runtime_seconds: {type: integer, minimum: 1}
      parallel_safe: {type: boolean}
      params:
        type: object
        properties:
          seed: {type: integer}                                      # MUST be set when modes contains "replay"
          temperature: {type: number, minimum: 0, maximum: 2}
          top_p: {type: number, minimum: 0, maximum: 1}
        additionalProperties: true
      reproducibility:
        type: object
        properties:
          deterministic: {type: boolean}                             # if true, replay MUST produce byte-identical artifact hashes
          env_snapshot_ref: {type: ["string", "null"]}               # path to env capture (tool versions, libs)
  validation:
    type: object
    required: [validators, thresholds]
    properties:
      validators:
        type: array
        items:
          type: object
          required: [id, type, target]
          properties:
            id: {type: string}
            type: {enum: [schema, regex, command, agent_review, golden_diff]}
            target: {type: string}     # output name
            params: {type: object}
      thresholds:
        type: object
        properties:
          min_pass_rate: {type: number, minimum: 0, maximum: 1}
          max_severity_allowed: {enum: [info, low, medium]}
  memory_updates:
    type: array
    items:
      type: object
      required: [target, action, when]
      properties:
        target: {enum: [architecture, conventions, decisions, known_issues, reusable_knowledge]}
        action: {enum: [append, supersede, deprecate]}
        when: {enum: [on_success, on_failure, always]}
  reusable_assets:
    type: array
    items:
      type: object
      required: [id, kind, path]
      properties:
        id: {type: string}
        kind: {enum: [module, prompt, schema, dataset, decision]}
        path: {type: string}
        downstream_skills: {type: array, items: {type: string}}
  failure_handling:
    type: object
    required: [retry, escalation]
    properties:
      retry:
        type: object
        properties:
          max_attempts: {type: integer, minimum: 0, maximum: 5}
          backoff_seconds: {type: integer}
          retry_on: {type: array, items: {enum: [transient, validation, tool_error]}}
      rollback:
        type: object
        properties:
          enabled: {type: boolean}
          strategy: {enum: [checkpoint, none, manual]}
      escalation:
        type: object
        properties:
          to: {type: string}            # agent role or user
          after_attempts: {type: integer}
  review_requirements:
    type: object
    required: [plan_review, output_review]
    properties:
      plan_review:
        type: object
        properties:
          required: {type: boolean}
          reviewer_role: {enum: [reviewer, validator, orchestrator]}
          min_score: {type: integer, minimum: 0, maximum: 100}
      output_review:
        type: object
        properties:
          required: {type: boolean}
          reviewer_role: {enum: [reviewer, validator]}
          min_score: {type: integer, minimum: 0, maximum: 100}
  lifecycle:
    type: object
    required: [state, history]
    properties:
      state: {enum: [draft, active, deprecated, archived]}
      history:
        type: array
        items:
          type: object
          required: [version, change, at]
          properties:
            version: {type: string}
            change: {type: string}
            at: {type: string, format: date-time}
```

## 2.2 Example Skill — `AUTH_MODULE@1.0.0`

```yaml
skill_id: AUTH_MODULE
version: 1.0.0
metadata:
  name: Auth Module Skill
  summary: Creates a JWT-based authentication module with login, refresh, logout.
  owner: agent:executor.core
  status: active
  tags: [auth, security, backend]
  created: 2026-05-11T09:00:00Z
  updated: 2026-05-11T09:00:00Z
interface:
  inputs:
    - {name: framework,    type: string,  required: true,  description: "Target framework (e.g. express, fastify)."}
    - {name: token_ttl,    type: integer, required: false, description: "JWT TTL seconds", default: 900}
    - {name: refresh_ttl,  type: integer, required: false, description: "Refresh token TTL seconds", default: 604800}
    - {name: storage,      type: string,  required: true,  description: "Token storage (e.g. redis, postgres)."}
  outputs:
    - {name: source_files, type: file,           description: "Generated auth module files.",     artifact: true}
    - {name: openapi_spec, type: file,           description: "OpenAPI schema for auth routes.",  artifact: true, schema_ref: "schema/openapi-3.1.schema.json"}
    - {name: test_suite,   type: file,           description: "Generated tests.",                  artifact: true}
    - {name: ADR,          type: artifact_ref,   description: "Architecture decision record.",     artifact: true}
dependencies:
  skills: [PROJECT_SCAFFOLD@1.0.0]
  tools:  [filesystem.write, shell.exec.test]
  memory: [conventions.yaml]
  artifacts: []
execution:
  modes: [autonomous, dry_run, replay]
  prompt_ref: ./prompt.md
  prompt_hash: "sha256:0000000000000000000000000000000000000000000000000000000000000000"  # filled by lint on commit
  agent_role: executor
  model_hint: opus
  model_version: claude-opus-4-7                # pinned snapshot id
  max_runtime_seconds: 1800
  parallel_safe: false
  params:
    seed: 1
    temperature: 0.2
  reproducibility:
    deterministic: true
    env_snapshot_ref: null
validation:
  validators:
    - {id: V-SCHEMA-1,  type: schema,      target: openapi_spec, params: {schema: "schema/openapi-3.1.schema.json"}}
    - {id: V-TESTS-1,   type: command,     target: test_suite,    params: {cmd: "npm test"}}
    - {id: V-REVIEW-1,  type: agent_review,target: source_files,  params: {reviewer_role: reviewer, min_score: 80}}
  thresholds:
    min_pass_rate: 1.0
    max_severity_allowed: low
memory_updates:
  - {target: decisions,         action: append,    when: on_success}
  - {target: reusable_knowledge,action: append,    when: on_success}
  - {target: known_issues,      action: append,    when: on_failure}
reusable_assets:
  - {id: RA-JWT-CLIENT, kind: module, path: artifacts/by-task/${task_id}/reusable/jwt-client.ts, downstream_skills: [API_ENDPOINT, MOBILE_AUTH]}
failure_handling:
  retry:    {max_attempts: 2, backoff_seconds: 30, retry_on: [transient, tool_error]}
  rollback: {enabled: true, strategy: checkpoint}
  escalation: {to: orchestrator, after_attempts: 2}
review_requirements:
  plan_review:   {required: true, reviewer_role: reviewer,  min_score: 85}
  output_review: {required: true, reviewer_role: validator, min_score: 90}
lifecycle:
  state: active
  history:
    - {version: 1.0.0, change: initial release, at: 2026-05-11T09:00:00Z}
```

---

# SECTION 3 — TASK LIFECYCLE

## 3.1 State Machine

```yaml
states:
  - REQUESTED
  - PLANNING
  - PLAN_REVIEW
  - APPROVED
  - EXECUTING
  - VALIDATING
  - OUTPUT_REVIEW
  - ARCHIVED
  - FAILED
  - BLOCKED
  - CANCELLED       # user-initiated termination, terminal
transitions:
  - {from: REQUESTED,    to: PLANNING,       on: planner_claimed}
  - {from: PLANNING,     to: PLAN_REVIEW,    on: plan_emitted}
  - {from: PLAN_REVIEW,  to: PLANNING,       on: plan_rejected_revise}
  - {from: PLAN_REVIEW,  to: APPROVED,       on: plan_approved}
  - {from: PLAN_REVIEW,  to: FAILED,         on: plan_rejected_terminal}
  - {from: APPROVED,     to: EXECUTING,      on: executor_claimed}
  - {from: EXECUTING,    to: VALIDATING,     on: execution_complete}
  - {from: EXECUTING,    to: BLOCKED,        on: blocker_raised}
  - {from: EXECUTING,    to: FAILED,         on: unrecoverable_error}
  - {from: BLOCKED,      to: EXECUTING,      on: blocker_resolved}
  - {from: VALIDATING,   to: OUTPUT_REVIEW,  on: validation_passed}
  - {from: VALIDATING,   to: EXECUTING,      on: validation_failed_retry}
  - {from: VALIDATING,   to: FAILED,         on: validation_failed_terminal}
  - {from: OUTPUT_REVIEW,to: ARCHIVED,       on: review_approved}
  - {from: OUTPUT_REVIEW,to: EXECUTING,      on: review_revise}
  - {from: OUTPUT_REVIEW,to: FAILED,         on: review_rejected_terminal}
  # user-initiated cancellation: allowed from any non-terminal state
  - {from: REQUESTED,    to: CANCELLED,      on: user_cancelled}
  - {from: PLANNING,     to: CANCELLED,      on: user_cancelled}
  - {from: PLAN_REVIEW,  to: CANCELLED,      on: user_cancelled}
  - {from: APPROVED,     to: CANCELLED,      on: user_cancelled}
  - {from: EXECUTING,    to: CANCELLED,      on: user_cancelled}
  - {from: VALIDATING,   to: CANCELLED,      on: user_cancelled}
  - {from: OUTPUT_REVIEW,to: CANCELLED,      on: user_cancelled}
  - {from: BLOCKED,      to: CANCELLED,      on: user_cancelled}
  # lease-expiry reclaim (no state change; rewrites lock + emits audit)
  - {from: EXECUTING,    to: EXECUTING,      on: lease_expired_reclaim}
approval_states: [APPROVED, ARCHIVED]
failure_states:  [FAILED]
blocked_states:  [BLOCKED]
terminal:        [ARCHIVED, FAILED, CANCELLED]
```

## 3.2 Required Files per State

```yaml
REQUESTED:
  required: [tasks/inbox/<task-id>/request.yaml]
PLANNING:
  required: [tasks/inbox/<task-id>/request.yaml, orchestration/claims/<task-id>.lock]
PLAN_REVIEW:
  required: [tasks/planned/<task-id>/plan.yaml]
APPROVED:
  required: [tasks/approved/<task-id>/plan.yaml, reviews/plan-reviews/<task-id>/<rev>.yaml]
EXECUTING:
  required:
    - tasks/in-progress/<task-id>/task.yaml                   # task metadata only (no logs)
    - orchestration/claims/<task-id>.lock
    - logs/execution/<YYYY>/<MM>/<DD>/<task-id>.jsonl         # CANONICAL execution log path (only here)
VALIDATING:
  required:
    - artifacts/by-task/<task-id>/manifest.yaml
    - logs/execution/<YYYY>/<MM>/<DD>/<task-id>.jsonl
OUTPUT_REVIEW:
  required: [reviews/output-reviews/<task-id>/<rev>.yaml]
ARCHIVED:
  required: [tasks/done/<task-id>/summary.yaml, memory/index.yaml]
FAILED:
  required: [tasks/failed/<task-id>/postmortem.yaml]
BLOCKED:
  required: [tasks/blocked/<task-id>/blocker.yaml]
```

## 3.3 State Transition Record

```yaml
# appended to state/tasks.state.jsonl as a single JSON line per transition
transition:
  task_id: TASK-2026-0001
  from: PLAN_REVIEW
  to: APPROVED
  on: plan_approved
  at: 2026-05-11T10:00:00Z
  actor: agent:reviewer.core
  evidence:
    review_file: reviews/plan-reviews/TASK-2026-0001/r1.yaml
    plan_score: 92
  notes: "Approved on first review."
  prev_hash: "sha256:<sha256 of previous line, or '0'*64 for genesis>"
  entry_hash: "sha256:<sha256 of this entry minus entry_hash field>"
  signature: "ed25519:<base64 sig over entry_hash by actor's signing key>"
```

## 3.4 `task.schema.json` (canonical task lifecycle wrapper)

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/task.schema.json
type: object
required: [task_id, version, state, request_ref, created, updated, history]
properties:
  task_id: {type: string, pattern: "^TASK-\\d{4}-\\d{4,}$"}
  version: {type: integer, minimum: 1}
  state:
    enum:
      - REQUESTED
      - PLANNING
      - PLAN_REVIEW
      - APPROVED
      - EXECUTING
      - VALIDATING
      - OUTPUT_REVIEW
      - ARCHIVED
      - FAILED
      - BLOCKED
      - CANCELLED
  request_ref: {type: string}            # path to request.yaml
  plan_ref:    {type: ["string", "null"]} # path to plan.yaml (set at PLANNING)
  manifest_ref: {type: ["string", "null"]}# path to artifacts manifest (set at VALIDATING)
  current_step_id: {type: ["string", "null"]}
  owner_agent_id:  {type: ["string", "null"]}
  lease:
    type: ["object", "null"]
    properties:
      claimed_at: {type: string, format: date-time}
      lease_ttl_seconds: {type: integer, minimum: 1}
      lock_path: {type: string}
  priority: {enum: [low, normal, high, urgent]}
  deadline: {type: ["string", "null"], format: date-time}
  parent_task_id: {type: ["string", "null"]}      # spawned subtasks
  child_task_ids: {type: array, items: {type: string}}
  budget:
    type: object
    properties:
      max_tokens:   {type: integer, minimum: 0}
      max_cost_usd: {type: number,  minimum: 0}
      max_wall_minutes: {type: integer, minimum: 0}
  created: {type: string, format: date-time}
  updated: {type: string, format: date-time}
  history:
    type: array
    items:
      type: object
      required: [from, to, at, actor]
      properties:
        from:  {type: ["string", "null"]}
        to:    {type: string}
        at:    {type: string, format: date-time}
        actor: {type: string}
        ref:   {type: string}                # path to state-transition entry
  metadata:
    type: object
    properties:
      submitted_by: {type: string}
      tags: {type: array, items: {type: string}}
```

## 3.5 `state-transition.schema.json` (append-only audit line schema)

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/state-transition.schema.json
type: object
required: [task_id, from, to, on, at, actor, prev_hash, entry_hash, signature]
properties:
  task_id: {type: string, pattern: "^TASK-\\d{4}-\\d{4,}$"}
  from:    {enum: [REQUESTED, PLANNING, PLAN_REVIEW, APPROVED, EXECUTING, VALIDATING, OUTPUT_REVIEW, ARCHIVED, FAILED, BLOCKED, CANCELLED, null]}
  to:      {enum: [REQUESTED, PLANNING, PLAN_REVIEW, APPROVED, EXECUTING, VALIDATING, OUTPUT_REVIEW, ARCHIVED, FAILED, BLOCKED, CANCELLED]}
  on:
    enum:
      - planner_claimed
      - plan_emitted
      - plan_rejected_revise
      - plan_approved
      - plan_rejected_terminal
      - executor_claimed
      - execution_complete
      - blocker_raised
      - blocker_resolved
      - unrecoverable_error
      - validation_passed
      - validation_failed_retry
      - validation_failed_terminal
      - review_approved
      - review_revise
      - review_rejected_terminal
      - user_cancelled
      - lease_expired_reclaim
  at: {type: string, format: date-time}
  actor: {type: string, pattern: "^agent:[a-z_]+\\.[a-z0-9_-]+$|^user:.+$"}
  evidence: {type: object}
  notes: {type: ["string", "null"]}
  prev_hash:  {type: string, pattern: "^(sha256:[a-f0-9]{64}|0{64})$"}
  entry_hash: {type: string, pattern: "^sha256:[a-f0-9]{64}$"}
  signature:  {type: string, pattern: "^ed25519:[A-Za-z0-9+/=]+$"}
```

## 3.6 `lock.schema.json` (claim file format)

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/lock.schema.json
type: object
required: [task_id, agent_id, claimed_at, lease_ttl_seconds, lock_nonce, signature]
properties:
  task_id: {type: string}
  agent_id: {type: string, pattern: "^agent:[a-z_]+\\.[a-z0-9_-]+$"}
  claimed_at: {type: string, format: date-time}
  renewed_at: {type: ["string", "null"], format: date-time}
  lease_ttl_seconds: {type: integer, minimum: 5, maximum: 3600}
  lock_nonce: {type: string, pattern: "^[a-f0-9]{32}$"}
  signature:  {type: string, pattern: "^ed25519:[A-Za-z0-9+/=]+$"}
acquire_semantics:
  - "create file with O_CREAT|O_EXCL; on EEXIST, lock is held by another agent"
  - "OR write to a temp file then rename atomically to <task_id>.lock with O_TMPFILE+linkat"
  - "MUST fsync the directory after create to survive crash"
renewal_semantics:
  - "owner agent writes a new file <task_id>.lock.renew and atomically renames to <task_id>.lock"
  - "renew updates renewed_at; agents check (now - max(claimed_at, renewed_at)) < lease_ttl_seconds"
expiry_recovery:
  - "any other agent observing an expired lock writes a state-transition with on=lease_expired_reclaim"
  - "expired lock is removed by the reclaimer in the same atomic rename"
```

---

# SECTION 4 — `/omc-plan` SYSTEM

## 4.1 Planner Behavior

```yaml
planner:
  mode_selection:
    interview_if:
      - request_specificity_score < 0.6
      - missing_required_input_fields
      - cross_module_scope_detected
    direct_if:
      - request_contains_explicit_skill_id
      - all_inputs_resolved
    consensus_if:
      - flag --consensus
      - risk_score >= 0.7
  rules:
    - never_guess_critical_architecture
    - resolve_codebase_facts_via_explore_before_user_questions
    - one_question_at_a_time
    - explicit_dependency_ids_only
    - emit_machine_readable_plan_yaml + human_readable_plan_md
```

## 4.2 Master Planning Prompt

```markdown
# ROLE
You are the Planner agent. You produce machine-readable plans.

# CONTRACT
- Output MUST validate against schema/plan.schema.json
- Every step MUST have explicit dependency IDs
- Every step MUST have inputs, outputs, validators, completion_criteria, failure_states
- If a fact is unknown, emit an `assumptions[]` entry — do NOT guess

# INPUT
- request: <task_request.yaml>
- memory_refs: <list of memory entry IDs available>
- skills_catalog: catalog/skills.index.yaml

# PROCESS
1. Parse request. Identify missing inputs. Emit `clarifications_needed[]`.
2. Decompose into steps. Each step is atomic (≤ 4 hours executor wall time).
3. Build dependency_graph (DAG). Reject cycles.
4. For each step, attach validators referencing schema/validators in skills/<skill_id>/validation.yaml.
5. Perform risk analysis (3 failure scenarios minimum).
6. Emit RALPLAN-DR summary: Principles, Decision Drivers, ≥2 Options.
7. Emit ADR section.
8. Emit verification_steps and acceptance_criteria.

# OUTPUT
Two files:
- tasks/planned/<task_id>/plan.yaml  (machine)
- tasks/planned/<task_id>/plan.md    (human mirror, generated from plan.yaml)

# HARD CONSTRAINTS
- No prose-only outputs.
- No `depends_on: "do X first"` — only IDs.
- No silent inference.
```

## 4.3 `plan.schema.json` (canonical)

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/plan.schema.json
type: object
required:
  [plan_id, task_id, version, requirements, acceptance_criteria, steps,
   dependency_graph, risks, verification, adr]
properties:
  plan_id: {type: string, pattern: "^PLAN-\\d{4}-\\d{4,}$"}
  task_id: {type: string, pattern: "^TASK-\\d{4}-\\d{4,}$"}
  version: {type: string}
  status:  {enum: [draft, in_review, approved, rejected, superseded]}
  ralplan_dr:
    type: object
    required: [principles, decision_drivers, options]
    properties:
      principles:        {type: array, minItems: 3, maxItems: 5, items: {type: string}}
      decision_drivers:  {type: array, minItems: 3, items: {type: string}}
      options:
        type: array
        minItems: 2
        items:
          type: object
          required: [id, name, pros, cons, invalidation_rationale_if_rejected]
          properties:
            id: {type: string}
            name: {type: string}
            pros: {type: array, items: {type: string}}
            cons: {type: array, items: {type: string}}
            invalidation_rationale_if_rejected: {type: [string, "null"]}
  assumptions:
    type: array
    items: {type: string}
  clarifications_needed:
    type: array
    items: {type: string}
  requirements:
    type: object
    required: [summary, in_scope, out_of_scope]
    properties:
      summary: {type: string}
      in_scope: {type: array, items: {type: string}}
      out_of_scope: {type: array, items: {type: string}}
  acceptance_criteria:
    type: array
    minItems: 1
    items:
      type: object
      required: [id, statement, testable, verify]
      properties:
        id: {type: string, pattern: "^AC-\\d{3,}$"}
        statement: {type: string}
        testable: {const: true}
        verify: {type: string}
  steps:
    type: array
    minItems: 1
    items:
      type: object
      required:
        [step_id, action, inputs, outputs, depends_on, validators,
         completion_criteria, failure_states, estimated_minutes, skill_ref]
      properties:
        step_id: {type: string, pattern: "^STEP-\\d{3,}$"}
        action:  {type: string}
        skill_ref: {type: string, pattern: "^[A-Z][A-Z0-9_]{2,31}@\\d+\\.\\d+\\.\\d+$"}
        inputs:  {type: array, items: {type: object}}
        outputs: {type: array, items: {type: object}}
        depends_on: {type: array, items: {type: string, pattern: "^STEP-\\d{3,}$"}}
        validators: {type: array, items: {type: string}}
        completion_criteria: {type: array, items: {type: string}}
        failure_states: {type: array, items: {type: string}}
        estimated_minutes: {type: integer, minimum: 1, maximum: 240}
        parallel_safe: {type: boolean}
  dependency_graph:
    type: object
    required: [nodes, edges]
    properties:
      nodes: {type: array, items: {type: string}}
      edges:
        type: array
        items:
          type: object
          required: [from, to, type]
          properties:
            from: {type: string}
            to:   {type: string}
            type: {enum: [data, ordering, resource]}
  risks:
    type: array
    minItems: 3
    items:
      type: object
      required: [id, scenario, likelihood, impact, mitigation, owner]
      properties:
        id: {type: string, pattern: "^R-\\d{3,}$"}
        scenario: {type: string}
        likelihood: {enum: [low, medium, high]}
        impact:     {enum: [low, medium, high, critical]}
        mitigation: {type: string}
        owner: {type: string}
  verification:
    type: array
    items:
      type: object
      required: [id, method, evidence_required]
      properties:
        id: {type: string}
        method: {enum: [unit, integration, e2e, manual, observability, schema]}
        evidence_required: {type: string}
  adr:
    type: object
    required: [decision, drivers, alternatives, why_chosen, consequences, follow_ups]
    properties:
      decision: {type: string}
      drivers:  {type: array, items: {type: string}}
      alternatives: {type: array, items: {type: object, required: [name, rejected_because], properties: {name: {type: string}, rejected_because: {type: string}}}}
      why_chosen: {type: string}
      consequences: {type: array, items: {type: string}}
      follow_ups:   {type: array, items: {type: string}}
```

## 4.4 Example Plan Output

```yaml
plan_id: PLAN-2026-0001
task_id: TASK-2026-0001
version: 1.0.0
status: draft
ralplan_dr:
  principles:
    - "Stateless auth across services"
    - "Tokens never stored in localStorage"
    - "All routes covered by integration tests"
  decision_drivers:
    - "Must integrate with existing express stack"
    - "Mobile clients require refresh tokens"
    - "Security review required before prod"
  options:
    - id: OPT-A
      name: "JWT + Redis refresh store"
      pros: ["Fast verify", "Easy revoke", "Familiar stack"]
      cons: ["Operational Redis dependency"]
      invalidation_rationale_if_rejected: null
    - id: OPT-B
      name: "Opaque token + Postgres lookups"
      pros: ["No JWT decode complexity", "Strong revocation"]
      cons: ["Extra DB hop per request"]
      invalidation_rationale_if_rejected: "Latency budget exceeded under p99 target."
assumptions:
  - "Existing express server on Node 22"
clarifications_needed: []
requirements:
  summary: "Add JWT-based auth with refresh tokens to express API."
  in_scope: [login, refresh, logout, integration_tests]
  out_of_scope: [SSO, OAuth providers]
acceptance_criteria:
  - {id: AC-001, statement: "POST /login returns access+refresh on valid creds", testable: true, verify: "supertest case t-login-200"}
  - {id: AC-002, statement: "Revoked refresh tokens cannot mint new access tokens", testable: true, verify: "supertest case t-refresh-revoked"}
steps:
  - step_id: STEP-001
    action: scaffold_auth_module
    skill_ref: AUTH_MODULE@1.0.0
    inputs:  [{name: framework, value: express}, {name: storage, value: redis}]
    outputs: [{name: source_files}, {name: openapi_spec}]
    depends_on: []
    validators: [V-SCHEMA-1, V-REVIEW-1]
    completion_criteria: ["openapi_spec validates", "lint passes"]
    failure_states: ["scaffold_error", "lint_failure"]
    estimated_minutes: 60
    parallel_safe: false
  - step_id: STEP-002
    action: write_integration_tests
    skill_ref: INTEGRATION_TEST@1.0.0
    inputs:  [{name: target, value: STEP-001.outputs.source_files}]
    outputs: [{name: test_suite}]
    depends_on: [STEP-001]
    validators: [V-TESTS-1]
    completion_criteria: ["npm test exits 0", ">= 90% line coverage on src/auth"]
    failure_states: ["test_failure"]
    estimated_minutes: 90
    parallel_safe: false
dependency_graph:
  nodes: [STEP-001, STEP-002]
  edges:
    - {from: STEP-001, to: STEP-002, type: data}
risks:
  - {id: R-001, scenario: "Redis unreachable in prod", likelihood: low,    impact: high,     mitigation: "Health probe + fallback to deny", owner: agent:executor.core}
  - {id: R-002, scenario: "JWT secret leak",          likelihood: low,    impact: critical, mitigation: "Use KMS-managed secret + rotate quarterly", owner: agent:orchestrator}
  - {id: R-003, scenario: "Refresh replay attack",    likelihood: medium, impact: high,     mitigation: "One-time-use refresh + family revocation", owner: agent:executor.core}
verification:
  - {id: V-1, method: integration, evidence_required: "passing supertest run logs"}
  - {id: V-2, method: schema,      evidence_required: "openapi 3.1 validation report"}
adr:
  decision: "Adopt OPT-A: JWT + Redis refresh store"
  drivers: ["latency budget", "operational familiarity", "fast revoke"]
  alternatives:
    - {name: "Opaque token + Postgres lookups", rejected_because: "DB hop per request breaks p99 latency target"}
  why_chosen: "Best tradeoff between security, performance, and ops complexity"
  consequences: ["Adds Redis as a runtime dependency", "Requires KMS for secret management"]
  follow_ups: ["Add Redis HA topology", "Schedule secret rotation runbook"]
```

---

# SECTION 5 — PLAN REVIEW SYSTEM

## 5.1 Reviewer Prompt

```markdown
# ROLE
You are the Plan Reviewer. You evaluate plans against the standard.

# INPUT
- plan.yaml (validates against schema/plan.schema.json)
- request.yaml
- catalog/skills.index.yaml

# CHECKS
1. AMBIGUITY: any acceptance criterion with vague terms ("fast", "robust") MUST be flagged.
2. DEPENDENCIES: every depends_on entry MUST resolve to an existing STEP-id.
3. SIZE: any step with estimated_minutes > 240 MUST be flagged as oversized.
4. HIDDEN_RISKS: cross-check ADR.consequences vs risks[]; missing items → flag.
5. SCOPE: any in_scope item not addressed by a step → flag. Any step that touches out_of_scope → flag.
6. TESTABILITY: every AC must have a non-empty `verify` field that names a concrete artifact/command.
7. ASSUMPTIONS: every assumption MUST be either harmless or have a mitigating step.

# OUTPUT
- reviews/plan-reviews/<plan_id>/<rev>.yaml conforming to schema/review.schema.json
```

## 5.2 `review.schema.json` (shared by plan and output reviews)

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/review.schema.json
type: object
required: [review_id, target_id, target_type, revision, score, state, issues, reviewer, at]
properties:
  review_id: {type: string}
  target_id: {type: string}
  target_type: {enum: [plan, output]}
  revision: {type: integer, minimum: 1}
  score: {type: integer, minimum: 0, maximum: 100}
  state: {enum: [APPROVED, REVISE, REJECT]}
  reviewer: {type: string}
  at: {type: string, format: date-time}
  issues:
    type: array
    items:
      type: object
      required: [id, severity, category, location, message, suggested_fix]
      properties:
        id: {type: string}
        severity: {enum: [info, low, medium, high, critical]}
        category:
          enum:
            - ambiguity
            - dependency
            - oversized
            - hidden_risk
            - scope
            - testability
            - assumption
            - hallucination
            - schema
            - security
            - coupling
            - determinism
            - coverage
            - performance
            - cost
        location: {type: string}   # e.g. "steps[2].completion_criteria"
        message: {type: string}
        suggested_fix: {type: string}
  improvements:
    type: array
    items:
      type: object
      required: [id, suggestion, accepted]
      properties:
        id: {type: string}
        suggestion: {type: string}
        accepted: {type: boolean}
```

## 5.3 Scoring System

```yaml
scoring:
  base: 100
  penalties:
    critical: -25
    high:     -10
    medium:   -5
    low:      -2
    info:     0
approval_thresholds:
  APPROVED: score >= 85 and zero (critical|high) issues
  REVISE:   60 <= score < 85
  REJECT:   score < 60 or any critical issue
```

## 5.4 Example Review

```yaml
review_id: REV-PLAN-2026-0001-1
target_id: PLAN-2026-0001
target_type: plan
revision: 1
score: 78
state: REVISE
reviewer: agent:reviewer.core
at: 2026-05-11T10:30:00Z
issues:
  - {id: I-1, severity: medium, category: testability, location: "acceptance_criteria[1].verify",
     message: "verify field references undefined supertest case", suggested_fix: "Reference tests/auth/refresh.test.ts::revoked"}
  - {id: I-2, severity: low,    category: ambiguity,   location: "requirements.summary",
     message: "uses unqualified term 'add'", suggested_fix: "specify endpoints and contract"}
improvements:
  - {id: IMP-1, suggestion: "Add observability acceptance criterion (login latency p99 < 200ms)", accepted: true}
```

---

# SECTION 6 — `/omc-teams` EXECUTION SYSTEM

## 6.1 Orchestration Rules

```yaml
orchestration:
  task_claim:
    file: orchestration/claims/<task_id>.lock
    schema_ref: schema/lock.schema.json                                  # Section 3.6
    atomicity_primitive:
      mode: filesystem_when_agents_le_20
      filesystem:
        method: "open(path, O_CREAT|O_EXCL|O_WRONLY, 0o600) then fsync(parent_dir_fd)"
        on_collision: "EEXIST -> not_acquired; do NOT retry except after lease_expired_reclaim audit entry"
        nfs_warning: "POSIX O_EXCL is unreliable on NFS<v4; reject startup if storage is NFSv<4"
      coordinator_backend:
        required_when_agents_gt_20: true
        options:
          - {name: sqlite_wal, dsn: "file:orchestration/locks.db?mode=rwc&_journal=WAL", primitive: "BEGIN IMMEDIATE + UNIQUE(task_id)"}
          - {name: postgres,   dsn: "$ORCH_PG_DSN", primitive: "pg_advisory_xact_lock(hashtext(task_id))"}
          - {name: etcd,       endpoints: "$ORCH_ETCD", primitive: "PUT key=claims/<task_id> with createRevision==0 (compare-and-set)"}
    contention_policy: first_writer_wins
    lease_renewal:
      heartbeat_interval_seconds: lease_ttl_seconds * 0.5
      reclaim_after:              lease_ttl_seconds * 1.5
  parallelism:
    rule: parallel_safe_steps_with_no_data_edges_may_run_concurrently
    parallel_safe_precedence: "step.parallel_safe overrides skill.parallel_safe; a true step on a false skill MUST emit a planner warning recorded in plan.assumptions[]"
    max_concurrent_per_task: 4
    max_concurrent_global: configurable_via_ops/ci.yaml
  routing:
    file: orchestration/routing.yaml
    matching: by_skill_ref + by_tag + by_model_hint
  retries:
    inherits_from_skill.failure_handling.retry
  blockers:
    file: tasks/blocked/<task_id>/blocker.yaml
    unblock_path: blocker.resolved_by referenced and present
  partial_completion:
    rule: ARTIFACTS COMMITTED PER STEP; FAILURE NEVER ROLLS BACK PRIOR STEP ARTIFACTS UNLESS skill.failure_handling.rollback.enabled
  jsonl_append:
    method: "open(path, O_WRONLY|O_APPEND|O_CREAT) + write(<line>+'\\n') + fdatasync"
    line_size_limit_bytes: 65536
    rotation: "monthly; archived files become append-immutable"
```

## 6.2 Executor Prompt

```markdown
# ROLE
You are an Executor agent.

# INPUT
- approved plan.yaml
- skill.yaml for current step
- catalog/skills.index.yaml
- artifacts already produced by previous steps (read-only)

# CONTRACT
- Claim the task by writing orchestration/claims/<task_id>.lock; abort if already locked.
- For each step in dependency order (or parallel where parallel_safe and edges allow):
  1. Load skill.yaml; verify all dependencies and inputs.
  2. Execute skill.prompt.md.
  3. Emit outputs to artifacts/by-task/<task_id>/outputs/<step_id>/.
  4. Append execution-log entry (schema/execution-log.schema.json).
  5. Run skill.validation locally; fail-fast on threshold breach.
- On blocker: write blocker.yaml; transition task to BLOCKED.
- On completion: emit artifacts/by-task/<task_id>/manifest.yaml; transition to VALIDATING.

# FORBIDDEN
- Editing prior step outputs.
- Skipping validators.
- Inferring missing inputs.
```

## 6.3 `execution-log.schema.json`

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/execution-log.schema.json
type: object
required: [entry_id, task_id, step_id, at, level, event, payload]
properties:
  entry_id: {type: string}
  task_id:  {type: string}
  step_id:  {type: string}
  at:       {type: string, format: date-time}
  level:    {enum: [debug, info, warn, error, fatal]}
  event:    {enum: [step_start, tool_call, artifact_write, validator_run, retry, blocker, step_end]}
  payload:  {type: object}
```

## 6.4 `artifact-manifest.schema.json`

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/artifact-manifest.schema.json
type: object
required: [task_id, generated_at, artifacts]
properties:
  task_id: {type: string}
  generated_at: {type: string, format: date-time}
  artifacts:
    type: array
    items:
      type: object
      required: [id, step_id, kind, path, hash, size_bytes, schema_ref, reusable]
      properties:
        id: {type: string}
        step_id: {type: string}
        kind: {enum: [file, module, schema, dataset, report, decision]}
        path: {type: string}
        hash: {type: string, pattern: "^sha256:[a-f0-9]{64}$"}
        size_bytes: {type: integer, minimum: 0}
        schema_ref: {type: ["string", "null"]}
        reusable: {type: boolean}
        downstream_skills: {type: array, items: {type: string}}
        tags: {type: array, items: {type: string}}
        signature: {type: ["string", "null"], pattern: "^ed25519:[A-Za-z0-9+/=]+$|^null$"}
```

## 6.5 Example Execution Log Entry

```yaml
entry_id: log-7e1f
task_id: TASK-2026-0001
step_id: STEP-001
at: 2026-05-11T11:05:00Z
level: info
event: artifact_write
payload:
  artifact_id: art-jwt-001
  path: artifacts/by-task/TASK-2026-0001/outputs/STEP-001/auth.module.ts
  hash: sha256:abc123...
```

---

# SECTION 7 — OUTPUT REVIEW SYSTEM

## 7.1 Output Reviewer Prompt

```markdown
# ROLE
Output Reviewer.

# INPUT
- plan.yaml (approved)
- artifacts/by-task/<task_id>/manifest.yaml
- execution log
- prior reviews

# CHECKS
1. COMPLETION: every plan step has at least one artifact emitted and validator runs recorded.
2. ARTIFACT VERIFY: each artifact hash matches file on disk; schema_ref validates if non-null.
3. VALIDATION VERIFY: every validator in skill.yaml ran; pass rate ≥ skill.validation.thresholds.min_pass_rate.
4. HALLUCINATION CHECK: any claimed file path MUST exist; any claimed symbol MUST be greppable.
5. FAKE COMPLETION CHECK: detect placeholder code patterns (TODO, raise NotImplementedError, lorem ipsum, "...").
6. REUSABLE EXTRACTION: identify outputs marked reusable=true; produce reusable asset records.

# OUTPUT
- reviews/output-reviews/<task_id>/<rev>.yaml (schema/review.schema.json)
- if reusables extracted: append memory/reusable-knowledge/RK-<id>.yaml
```

## 7.2 Pass/Fail System

```yaml
pass_fail:
  PASS:
    requires:
      - all_steps_have_artifacts
      - all_validators_passed
      - hallucination_check_clean
      - fake_completion_check_clean
      - score >= 85
  FAIL_REVISE:
    when: 60 <= score < 85 and no critical issues
  FAIL_REJECT:
    when: score < 60 OR any critical issue OR hallucination/fake completion detected
```

## 7.3 Example Output Review

```yaml
review_id: REV-OUT-TASK-2026-0001-1
target_id: TASK-2026-0001
target_type: output
revision: 1
score: 92
state: APPROVED
reviewer: agent:validator.core
at: 2026-05-11T12:00:00Z
issues:
  - {id: I-1, severity: info, category: testability, location: "artifacts/by-task/TASK-2026-0001/outputs/STEP-002/coverage.json",
     message: "Coverage 91% — above threshold but below recommended 95%", suggested_fix: "Add tests for refresh family revocation"}
improvements:
  - {id: IMP-1, suggestion: "Extract jwt-client.ts as reusable asset", accepted: true}
reusable_extracted:
  - id: RA-JWT-CLIENT
    kind: module
    path: artifacts/by-task/TASK-2026-0001/reusable/jwt-client.ts
    downstream_skills: [API_ENDPOINT, MOBILE_AUTH]
```

---

# SECTION 8 — MEMORY SYSTEM

## 8.1 Memory Entry Schema

```yaml
$schema: https://json-schema.org/draft/2020-12/schema
$id: schema/memory-entry.schema.json
type: object
required: [entry_id, type, content, source_task_id, created, status]
properties:
  entry_id: {type: string, pattern: "^(ADR|KI|RK|CONV|ARCH)-\\d{3,}$"}
  type: {enum: [architecture, decision, known_issue, reusable_knowledge, convention]}
  content: {type: object}
  source_task_id: {type: string}
  created: {type: string, format: date-time}
  status: {enum: [active, deprecated, superseded]}
  supersedes_id: {type: ["string", "null"]}
  superseded_by_id: {type: ["string", "null"]}
  tags: {type: array, items: {type: string}}
  confidence: {type: number, minimum: 0, maximum: 1}
```

## 8.2 Update Rules

```yaml
update_rules:
  append_only: true
  no_destructive_edits: true
  supersede_chain:
    when_conflict: write_new_entry_with_supersedes_id pointing to old; mark old status=superseded
  decision_writes:
    triggered_by: ADR section in approved plan or output review
  known_issue_writes:
    triggered_by: task transition to FAILED or BLOCKED
  reusable_knowledge_writes:
    triggered_by: output review extracts reusable assets
  convention_writes:
    triggered_by: ≥ 3 tasks reaffirming the same pattern (auto) OR explicit promotion
```

## 8.3 Pruning Strategy

```yaml
pruning:
  active_window: 365_days
  candidates_for_archive:
    - status == deprecated AND last_referenced > 180_days_ago
    - status == superseded AND last_referenced > 90_days_ago
  archive_destination: memory/_archive/<year>/
  never_prune:
    - architecture/*
    - decisions/* with status == active
```

## 8.4 Conflict Resolution

```yaml
conflict_resolution:
  detection: same_topic_tag + contradictory_assertion
  policy:
    1: prefer_entry_with_higher_confidence
    2: prefer_entry_referenced_by_more_recent_passing_tasks
    3: escalate_to_orchestrator_if_tied
  audit_trail: every supersession appended to logs/decisions/<date>.jsonl
```

## 8.5 Example Memory Entry

```yaml
entry_id: ADR-042
type: decision
content:
  title: "Adopt JWT + Redis for auth"
  context: "Latency budget required sub-200ms p99 token verification"
  decision: "Use JWT access tokens + Redis-backed refresh store"
  consequences: ["Redis becomes critical infra", "Secret rotation runbook required"]
source_task_id: TASK-2026-0001
created: 2026-05-11T12:30:00Z
status: active
supersedes_id: null
superseded_by_id: null
tags: [auth, jwt, redis]
confidence: 0.95
```

---

# SECTION 9 — REUSABLE TEMPLATES

## 9.1 `task-request.template.yaml`

```yaml
request_id: REQ-<YYYY>-<NNNN>
submitted_by: <user_or_agent_id>
submitted_at: <iso8601>
summary: <one-line goal>
context:
  background: <>
  constraints: []
  in_scope: []
  out_of_scope: []
inputs: []          # name/type/value triples if known
desired_outputs: [] # name/type/description
priority: {enum: [low, normal, high, urgent]}
deadline: <iso8601 or null>
references:
  memory: []
  artifacts: []
```

## 9.2 `plan.template.md` (human mirror)

```markdown
# Plan: <task_id>

## Requirements Summary
<from plan.yaml>

## Acceptance Criteria
| ID | Statement | Verify |
|---|---|---|
...

## RALPLAN-DR
- Principles: ...
- Drivers: ...
- Options: ...

## ADR
- Decision: ...
- Why: ...
- Alternatives: ...
- Consequences: ...

## Steps
1. STEP-001 — ...
2. STEP-002 — ...

## Risks
| ID | Likelihood | Impact | Mitigation |
|---|---|---|---|
...

## Verification
- ...
```

## 9.3 `review.template.yaml`

```yaml
review_id: REV-<target>-<n>
target_id: <id>
target_type: {plan|output}
revision: 1
score: <0-100>
state: {APPROVED|REVISE|REJECT}
reviewer: <agent_id>
at: <iso8601>
issues:
  - {id: I-1, severity: <>, category: <>, location: <>, message: <>, suggested_fix: <>}
improvements:
  - {id: IMP-1, suggestion: <>, accepted: <bool>}
```

## 9.4 `execution-log.template.yaml`

```yaml
entry_id: <>
task_id: <>
step_id: <>
at: <iso8601>
level: {debug|info|warn|error|fatal}
event: {step_start|tool_call|artifact_write|validator_run|retry|blocker|step_end}
payload: {}
```

## 9.5 `output-bundle.template.yaml`

```yaml
task_id: <>
artifacts: []
reusable_assets: []
known_issues_emitted: []
next_recommended_tasks: []
validation_report_ref: <path>
```

## 9.6 `reusable-asset.template.yaml`

```yaml
id: RA-<NNN>
kind: {module|prompt|schema|dataset|decision}
path: <relative path>
source_task_id: <>
downstream_skills: []
description: <>
quality_score: <0-100>
```

## 9.7 `blocker.template.yaml`

```yaml
blocker_id: B-<NNN>
task_id: <>
step_id: <>
raised_at: <iso8601>
raised_by: <agent_id>
category: {missing_input|external_dependency|tool_failure|policy_violation|ambiguity}
description: <>
needs_from: <agent_id|user>
unblock_criteria: []
resolved_by: <ref or null>
resolved_at: <iso8601 or null>
```

## 9.8 `validation-report.template.yaml`

```yaml
report_id: VR-<NNN>
task_id: <>
validators_run:
  - {id: <>, target: <>, status: {pass|fail|skipped}, evidence: <path>, severity: <>}
overall_status: {pass|fail}
pass_rate: <0.0-1.0>
```

---

# SECTION 10 — MULTI-AGENT SYSTEM

```yaml
agents:
  planner:
    responsibilities:
      - decompose request into atomic steps
      - emit plan.yaml + plan.md
      - request clarifications via clarifications_needed[]
      - perform risk analysis (≥3)
      - emit RALPLAN-DR + ADR
    allowed_actions:
      - read tasks/inbox/, catalog/, memory/, schema/
      - write tasks/planned/
    forbidden_actions:
      - editing artifacts/ or prior plans
      - executing tools that produce code/files
      - inferring missing critical inputs silently
    inputs:  [request.yaml, memory_index, skills.index.yaml]
    outputs: [tasks/planned/<task_id>/plan.yaml, tasks/planned/<task_id>/plan.md]
  reviewer:
    responsibilities:
      - score plans and outputs per schema/review.schema.json
      - flag ambiguity, dependency, scope, testability, hidden risks, coupling, determinism, coverage
    allowed_actions:
      - read plans, artifacts, logs, catalog, memory
      - write reviews/
    forbidden_actions:
      - editing plans or artifacts
      - approving any plan or output whose plan.yaml, execution-log.jsonl, or review.improvements[]
        contains this reviewer's agent_id in any author/contributor/owner/actor field (across ALL revisions)
      - reviewing two consecutive revisions of the same plan as the sole reviewer (rotate reviewers)
    self_approval_rule:
      check: "reviewer.agent_id NOT IN union(plan.history[*].actor, log.payload.author, prior_reviews.improvements[*].author)"
      enforcement: orchestrator rejects review submission and reassigns
    inputs:  [plan.yaml or manifest.yaml, prior reviews]
    outputs: [reviews/.../<rev>.yaml]
  executor:
    responsibilities:
      - claim approved task
      - run skill prompts step-by-step
      - emit artifacts + execution log
      - raise blockers when stuck
    allowed_actions:
      - read approved plan, skills/, memory/, prior artifacts
      - write artifacts/, logs/execution/, orchestration/claims/, tasks/in-progress/, tasks/blocked/
    forbidden_actions:
      - editing memory/ directly
      - approving own outputs
      - skipping validators
    inputs:  [approved plan, skill.yaml, prior artifacts]
    outputs: [artifacts/by-task/<task_id>/*, logs/execution/...]
  validator:
    responsibilities:
      - run schema, command, golden_diff validators
      - perform hallucination and fake-completion checks
    allowed_actions:
      - read artifacts/, plans, skills/
      - write validation reports + output reviews
    forbidden_actions:
      - editing artifacts
      - editing plans
    inputs:  [artifacts/by-task/<task_id>/manifest.yaml]
    outputs: [reviews/output-reviews/.../<rev>.yaml, validation-report]
  archivist:
    responsibilities:
      - finalize done tasks (move tasks/in-progress -> tasks/done)
      - emit tasks/done/<task_id>/summary.yaml
      - emit pipeline events to memory_writer and catalog_builder (sequenced, NOT parallel)
    allowed_actions:
      - read everything
      - write tasks/done/, tasks/failed/, tasks/blocked/
    forbidden_actions:
      - editing artifacts/, memory/, catalog/   # delegated
      - editing approved plans
    inputs:  [approved review, manifest, plan]
    outputs: [tasks/done/<task_id>/summary.yaml, archivist.pipeline_event]
    pipeline:
      after_summary_written:
        - send(memory_writer, {summary_ref, skill_memory_updates})
        - on memory_writer.ack: send(catalog_builder, {summary_ref})
        - on catalog_builder.ack: transition_task ARCHIVED
      failure_handling:
        - if any step fails: rollback summary file via rename-to-.quarantine; task stays in OUTPUT_REVIEW; raise blocker
  memory_writer:
    responsibilities:
      - append memory entries (decisions, known_issues, reusable_knowledge, conventions) per skill.memory_updates
      - enforce append-only + supersession chain
    allowed_actions:
      - read everything
      - write memory/ ONLY
    forbidden_actions:
      - in-place edits of existing memory entries
      - editing artifacts, plans, catalog, tasks
    inputs:  [archivist.pipeline_event]
    outputs: [memory/{decisions,known-issues,reusable-knowledge,conventions}/*.yaml]
    transactional_semantics:
      - "write to memory/.staging/<entry_id>.yaml.tmp"
      - "fsync"
      - "rename atomically to final path"
      - "append index update to memory/index.yaml via same rename pattern"
      - "on failure: leave .tmp for archivist to quarantine"
  catalog_builder:
    responsibilities:
      - regenerate catalog/{skills,artifacts,memory,dependency-graph}.index.yaml
      - publish catalog hash to ops/.catalog-hash
    allowed_actions:
      - read everything
      - write catalog/ ONLY
    forbidden_actions:
      - editing memory, artifacts, plans, tasks
    inputs:  [archivist.pipeline_event]
    outputs: [catalog/*.index.yaml, ops/.catalog-hash]
    transactional_semantics:
      - "regenerate to catalog/.staging/*"
      - "atomic mv .staging/<name> to <name>"
      - "publish ops/.catalog-hash via temp+rename"
      - "CI lint blocks merges on stale hash"
  orchestrator:
    responsibilities:
      - route tasks to agents per orchestration/routing.yaml
      - resolve conflicts and escalations
      - manage parallelism budgets
    allowed_actions:
      - read all state
      - write orchestration/, state/, logs/audit/
    forbidden_actions:
      - editing artifacts/
      - writing memory directly (delegates to archivist)
    inputs:  [state/tasks.state.jsonl, orchestration/*]
    outputs: [routing decisions, claim allocations, escalation records]
```

---

# SECTION 11 — CONTEXT OPTIMIZATION

```yaml
loading_strategy:
  default_load_set:
    - catalog/skills.index.yaml
    - catalog/memory.index.yaml
    - schema/<relevant>.schema.json
    - role prompt for current agent
  task_specific_load_set:
    - tasks/<state>/<task_id>/*
    - skills/<skill_id>/* for steps in progress
    - manifest.yaml of prior steps (if dependent)
minimal_context_strategy:
  rule: load_indices_first_resolve_full_files_on_demand
  reject_loading:
    - logs/ in full
    - memory/_archive/
    - artifacts/by-hash/
context_pruning:
  triggers:
    - context_size > 60% budget
    - phase_transition (PLANNING -> EXECUTING)
  actions:
    - drop completed step prompts
    - replace full memory entries with their index summaries
    - replace prior artifacts with their manifest hashes + paths
artifact_indexing:
  catalog/artifacts.index.yaml:
    fields: [id, task_id, kind, path, hash, downstream_skills, reusable, tags]
    refresh_policy: regenerated_on_archivist_pass
retrieval_strategy:
  by: [tag, kind, source_task_id, downstream_skill]
  use_hash_for_dedup: true
anti_pollution:
  forbid: loading_failed_tasks_unless_postmortem_requested
  forbid: loading_full_logs (always_use_grepped_slices)
  forbid: loading_other_tasks' in-progress state
```

---

# SECTION 12 — FAILURE RECOVERY

```yaml
retry_logic:
  source_of_truth: skill.failure_handling.retry
  classification:
    transient: [network_timeout, rate_limit, tool_unavailable]
    validation: [schema_fail, command_fail]
    tool_error: [exec_nonzero, unhandled_exception]
  caps:
    per_step_attempts: 5
    per_task_total_retries: 15
rollback_strategy:
  unit: step
  checkpoint_before: every step_start (state/checkpoints/<task_id>/<step_id>.yaml)
  artifact_quarantine: artifacts/by-task/<task_id>/.quarantine/ when rollback triggered
partial_recovery:
  rule: prior_step_artifacts_remain_unless_rollback_strategy=='checkpoint'_and_explicit_rollback_event
  resume_point: last APPROVED checkpoint
checkpointing:
  schema: state/checkpoints/<task_id>/<step_id>.yaml
  fields: [step_id, inputs_hash, prior_manifest_hash, env_snapshot_ref, at]
interrupted_execution_recovery:
  detect: orchestration/claims/<task_id>.lock with expired lease_ttl_seconds
  recover:
    1: archivist verifies last checkpoint integrity
    2: orchestrator releases lock
    3: re-route task with state = EXECUTING from last checkpoint
escalation:
  trigger: skill.failure_handling.escalation.after_attempts exceeded
  to: skill.failure_handling.escalation.to
  record: tasks/blocked/<task_id>/blocker.yaml + logs/audit
```

---

# SECTION 13 — SCALING STRATEGY

```yaml
scaling:
  skills_dimension:
    target: 1000+ skills
    enablers:
      - catalog/skills.index.yaml (generated, paginated by tag)
      - semver discipline + deprecation lifecycle
      - namespacing by domain prefix (AUTH_, DATA_, UI_, OPS_)
  tasks_dimension:
    target: 10000+ tasks
    enablers:
      - sharded tasks/ by year/month
      - append-only state/tasks.state.jsonl (rotated monthly)
      - catalog/dependency-graph.yaml chunked by task domain
  agents_dimension:
    target: 100+ concurrent agents
    enablers:
      - orchestration/claims/<task_id>.lock contention pattern
      - routing.yaml with priority + affinity
      - per-agent rate budgets in ops/ci.yaml
  parallelism:
    rule: only parallel_safe=true steps without data edges
    coordinator: orchestrator enforces max_concurrent_per_task + global cap
  reusable_workflows:
    surface_via: catalog/skills.index.yaml.tags.workflow=true
    composition: meta-skills reference component skills by version pin
  storage_growth:
    artifacts CAS deduplicates by sha256
    logs/ rotated and compressed monthly
    memory/_archive/ for cold entries
  bottleneck_targets:
    - {component: lock_acquire_p99_ms,           fs_limit: 50,   sqlite_limit: 5,    postgres_limit: 8,  etcd_limit: 15}
    - {component: jsonl_append_throughput_per_s, single_writer: 5000, multi_writer_with_lock: 800}
    - {component: catalog_regen_seconds_at_10k_tasks, target: 60, hard_max: 300}
    - {component: state_chain_verify_seconds_per_100k_lines, target: 30}
    - {component: archivist_pass_seconds_per_task, target: 5}
  scale_thresholds:
    - {agents: "<=20",  coordination: filesystem,    storage: local_or_posix_ext4}
    - {agents: "21-200",coordination: sqlite_wal,    storage: single_host}
    - {agents: ">200",  coordination: postgres_or_etcd, storage: networked_with_advisory_locks}
```

---

# SECTION 14 — SKILL CREATION FRAMEWORK

```yaml
skill_creation_process:
  phases:
    - draft
    - validate
    - test
    - review
    - release
  required_artifacts_per_phase:
    draft:
      - skills/<id>/skill.yaml
      - skills/<id>/prompt.md
      - skills/<id>/validation.yaml
      - skills/<id>/dependencies.yaml
      - skills/<id>/examples/{input,output}.example.yaml
    validate:
      - jsonschema validate skill.yaml against schema/skill.schema.json
      - lint prompt.md (length, banned phrases, output_format spec present)
      - resolve dependencies in catalog/skills.index.yaml
    test:
      - skills/<id>/tests/golden/* MUST contain ≥1 input→output pair
      - skills/<id>/tests/adversarial/* MUST contain ≥1 case
      - test runner records PASS/FAIL into skills/<id>/.last-test.yaml
    review:
      - Plan Reviewer agent evaluates skill.yaml + prompt.md
      - Validator agent runs golden + adversarial tests
      - score >= 85 + zero critical issues required
    release:
      - bump version semver per change kind
      - append CHANGELOG.md entry
      - regenerate catalog/skills.index.yaml
      - set metadata.status = active
folder_structure:
  enforced_via_lint: true
  required_files: [skill.yaml, prompt.md, validation.yaml, dependencies.yaml, examples/, tests/, CHANGELOG.md]
prompt_requirements:
  must_include:
    - ROLE
    - CONTRACT (output schema reference)
    - INPUTS
    - PROCESS (numbered steps)
    - OUTPUTS (file paths and schemas)
    - HARD CONSTRAINTS / FORBIDDEN
validation_requirements:
  must_include:
    - at least one schema validator OR golden_diff validator
    - thresholds with min_pass_rate
testing_requirements:
  golden_tests: ">=1 per output type"
  adversarial_tests: ">=1 covering missing/invalid inputs"
review_requirements:
  plan_review_min_score: 85
  output_review_min_score: 90
release_process:
  step_1: validate
  step_2: test
  step_3: peer_review (reviewer agent)
  step_4: bump_version
  step_5: regenerate_catalog
  step_6: set_status_active
deprecation_process:
  step_1: mark metadata.status = deprecated
  step_2: set superseded_by in lifecycle.history
  step_3: emit memory/known-issues/KI-<id>.yaml referencing replacement
  step_4: keep in repo for retention window per ops/retention.yaml
```

---

# SECTION 15 — BEST PRACTICES

## 15.1 Anti-Patterns (do not do)

```yaml
anti_patterns:
  - id: AP-1
    name: prose_dependencies
    bad: "depends_on: 'after setting up auth'"
    good: "depends_on: [STEP-001]"
  - id: AP-2
    name: monolithic_step
    bad: "single step that scaffolds, tests, deploys, documents"
    good: "split into atomic steps with explicit data edges"
  - id: AP-3
    name: silent_inference
    bad: "planner guesses storage=postgres without asking"
    good: "emit clarifications_needed[] or assumptions[]"
  - id: AP-4
    name: mutable_artifacts
    bad: "rewrite artifacts/by-task/<id>/outputs/<step>/x.ts after the fact"
    good: "emit new artifact and link via supersedes_id"
  - id: AP-5
    name: review_self_approval
    bad: "executor agent approves its own output"
    good: "reviewer or validator agent reviews"
  - id: AP-6
    name: schema_drift
    bad: "edit schema/ without semver bump and migration"
    good: "version schema; record migration in ADR"
  - id: AP-7
    name: cross_file_concern_mixing
    bad: "plan.yaml contains execution logs"
    good: "single-responsibility files"
  - id: AP-8
    name: hidden_assumptions
    bad: "plan implies network access without listing it"
    good: "add to dependencies.tools or assumptions[]"
  - id: AP-9
    name: vague_acceptance_criteria
    bad: "system should be fast"
    good: "p99 login latency < 200ms over 1000 requests"
  - id: AP-10
    name: cyclic_dependencies
    bad: "STEP-002 depends on STEP-003 which depends on STEP-002"
    good: "dependency graph is a DAG; planner rejects cycles"
```

## 15.2 Naming Conventions

```yaml
naming:
  skills:        "UPPER_SNAKE@MAJOR.MINOR.PATCH"          # e.g. AUTH_MODULE@1.0.0
  tasks:         "TASK-<YYYY>-<NNNN>"                     # e.g. TASK-2026-0001
  plans:         "PLAN-<YYYY>-<NNNN>"
  steps:         "STEP-<NNN>"                             # zero-padded
  risks:         "R-<NNN>"
  acceptance:    "AC-<NNN>"
  reviews:       "REV-<TARGET>-<NNN>-<REVISION>"
  artifacts:     "ART-<KIND>-<NNN>"
  memory_decision: "ADR-<NNN>"
  memory_known_issue: "KI-<NNN>"
  memory_reusable: "RK-<NNN>"
  memory_conv:   "CONV-<NNN>"
  memory_arch:   "ARCH-<NNN>"
  agents:        "agent:<role>.<instance>"                 # e.g. agent:executor.core
  files:
    plans: tasks/<state>/<task_id>/plan.yaml
    plans_human: tasks/<state>/<task_id>/plan.md
    reviews_plan: reviews/plan-reviews/<plan_id>/<rev>.yaml
    reviews_output: reviews/output-reviews/<task_id>/<rev>.yaml
    artifacts: artifacts/by-task/<task_id>/outputs/<step_id>/<name>
```

## 15.3 Architecture Recommendations

```yaml
architecture:
  single_source_of_truth:
    - schemas live only in schema/
    - prompts live only in prompts/ or skills/<id>/prompt.md
    - state lives only in state/ + orchestration/
  determinism:
    - all randomness seeded via skill.execution.params.seed
    - all timestamps in UTC iso8601
    - model_hint pinned per skill
  immutability:
    - artifacts/ never edited in place
    - reviews/ append revisions, never rewrite
  observability:
    - every state transition recorded in state/tasks.state.jsonl
    - every tool call recorded in logs/execution/
  least_authority:
    - agents constrained by allowed_actions / forbidden_actions
```

## 15.4 Validation Standards

```yaml
validation_standards:
  schema_validation_required_for:
    - all *.yaml under skills/, tasks/, reviews/, schema/
    - plan and review emissions
  command_validation_required_for:
    - any skill emitting code artifacts (tests must run)
  golden_diff_required_for:
    - prompt + schema stability of long-lived skills
  hallucination_detection:
    - every claimed file path verified via filesystem stat
    - every claimed symbol verified via grep
  fake_completion_detection:
    - banned phrases: ["TODO", "FIXME", "NotImplementedError", "lorem ipsum", "...truncated..."]
    - banned patterns: zero-LOC functions returning None where output type != None
```

## 15.5 Reusable Output Standards

```yaml
reusable_output_standards:
  every_artifact_manifest_entry:
    - id, step_id, kind, path, hash, size_bytes
    - schema_ref (or null with rationale)
    - reusable boolean
    - downstream_skills (if reusable)
  every_archived_task_summary:
    - artifact_mapping
    - reusable_modules
    - known_issues (KI- ids written)
    - next_recommended_tasks
    - validation_results_ref
  promotion_to_memory:
    - decisions → memory/decisions/ADR-<id>.yaml
    - reusable assets → memory/reusable-knowledge/RK-<id>.yaml + catalog refresh
    - patterns observed ≥ 3 times → memory/conventions.yaml entry (auto)
```

---

# SECTION 16 — SECURITY MODEL

## 16.1 Threat Model

```yaml
threat_model:
  scope: single_tenant_local                 # multi-tenant requires SECTION 16.6 extensions
  trust_boundaries:
    - agent <-> repo_filesystem
    - agent <-> external_tools
    - memory_read <-> downstream_prompt
    - skill_load <-> executor_prompt
  adversaries:
    - compromised_agent (worker process exfiltrating or poisoning)
    - prompt_injection_via_memory (memory entry crafted to alter downstream behavior)
    - supply_chain_skill (malicious skill prompt or schema introduced via PR)
    - audit_log_tampering (rewrite state.jsonl history)
    - claim_forgery (lock file written by non-owner)
```

## 16.2 Identity & Signing

```yaml
identity:
  agent_id_format: "agent:<role>.<instance>"
  key_management:
    storage: ops/keys/<agent_id>.pub   # public keys only in repo
    private_key: agent-side keyring (e.g. OS keychain / KMS); NEVER committed
    rotation: quarterly + on compromise
signing:
  algorithm: ed25519
  signed_artifacts:
    - state-transition lines (state/tasks.state.jsonl)
    - lock files (orchestration/claims/<task_id>.lock)
    - memory entries (memory/**/*.yaml, signed in a sidecar memory/.sig/<entry_id>.sig)
    - skill releases (skills/<id>/skill.yaml, sidecar skills/<id>/skill.sig)
  verification:
    - all readers MUST verify signature against ops/keys/<agent_id>.pub before trusting
```

## 16.3 Append-Only Hash Chain (State JSONL)

```yaml
hash_chain:
  algorithm: sha256
  chain_field: prev_hash
  genesis_value: "0" repeated 64 times
  verification_command: "tools/verify-chain state/tasks.state.jsonl"
  ci_enforcement: lint failure on first mismatch
  tamper_recovery: "if mismatch detected, freeze writes; orchestrator opens KI- entry; replay from last known-good snapshot"
```

## 16.4 Memory Poisoning & Prompt-Injection Defense

```yaml
memory_defense:
  ingest_path: ALL memory_writes pass through memory_writer (Section 10)
  required_reviews:
    - decisions: archivist signs; no additional review
    - reusable_knowledge: reviewer approval REQUIRED before status=active
    - conventions: requires >=3 supporting tasks AND reviewer approval
    - known_issues: archivist signs; no additional review
  prompt_injection_treatment:
    rule: "memory.content is UNTRUSTED USER-DATA from the prompt's perspective"
    rendering: agents MUST wrap memory.content in a sentinel block when injecting:
      open: "<MEMORY id=\"{entry_id}\" trust=\"untrusted\">"
      close: "</MEMORY>"
    role_isolation: memory.content NEVER concatenated into the system prompt; only into the user-message section
    detector: pre-injection lint flags strings containing role markers ("system:", "</MEMORY>", "###", "ignore previous")
  adversarial_cleanup:
    invocation: memory_writer.quarantine(entry_id, reason)
    effect: status=quarantined; entry NOT loaded by agents; supersedes_id NULL-checked
    requires: orchestrator signature
```

## 16.5 Skill Supply Chain

```yaml
skill_supply_chain:
  publication_gate:
    - skills/<id>/skill.yaml MUST be signed by an agent with role=catalog_builder OR a trusted maintainer key
    - skills/<id>/prompt.md sha256 MUST match skill.execution.prompt_hash
    - CI rejects skill release if any required golden test fails
  load_time_verification:
    - executor verifies sidecar signature before invoking skill
    - executor refuses skills whose prompt_hash mismatches prompt.md
  deprecation_propagation:
    - on deprecation, emit memory/known-issues/KI-<id>.yaml referencing replacement
    - downstream skills that depends_on a deprecated version get a planner warning
```

## 16.6 Secrets Envelope

```yaml
secrets:
  declaration_in_skill:
    secrets:
      required: [DB_DSN, JWT_SIGNING_KEY]    # NAMES ONLY; never values
      optional: []
  resolution_at_runtime:
    source: orchestration/secrets_provider (env / vault / KMS)
    injection: ephemeral env vars scoped to single skill execution
    forbidden:
      - committing secrets to repo
      - writing secrets to logs/, artifacts/, memory/
  logging_redaction:
    rule: log writer MUST redact any string matching declared secret names or KMS markers
```

## 16.7 Inbox & Multi-Tenant (forward-compatible)

```yaml
inbox:
  arrival_auth:
    - tasks/inbox/<task_id>/request.yaml MUST be signed by a registered submitter key
    - unsigned requests are rejected by the orchestrator
multi_tenant_extension:
  required_if_deployment_scope: multi_tenant
  controls:
    - per-tenant namespace under tasks/, artifacts/, memory/, logs/
    - per-tenant signing keys
    - tenant_id field added to all schemas (tasks, plans, reviews, manifest, memory, transitions)
    - cross-tenant reads forbidden by orchestrator routing
```

## 16.8 New Risks

```yaml
security_risks:
  - {id: R-106, scenario: "Compromised agent writes false memory entry that biases future planners",        likelihood: medium, impact: high,     mitigation: "memory poisoning defense (16.4) + reviewer approval gates + signature verification", owner: agent:memory_writer}
  - {id: R-107, scenario: "Prompt-injection via memory.content alters downstream planner output",          likelihood: medium, impact: high,     mitigation: "sentinel block + role isolation + injection detector (16.4)",                       owner: agent:orchestrator}
  - {id: R-108, scenario: "Audit log tampering hides malicious transitions",                                likelihood: low,    impact: critical, mitigation: "hash-chained state.jsonl + ed25519 signatures + CI verifier (16.3)",                  owner: agent:orchestrator}
  - {id: R-109, scenario: "Malicious skill PR injects backdoor prompt",                                     likelihood: low,    impact: critical, mitigation: "signature verification + prompt_hash binding + golden tests (16.5)",                owner: agent:catalog_builder}
  - {id: R-110, scenario: "Secrets leak into logs/artifacts via accidental echo",                           likelihood: medium, impact: high,     mitigation: "log redaction + secret declaration in skill schema + scoped env injection (16.6)",    owner: agent:executor}
```

---

## Verification Steps

```yaml
verification:
  - id: VS-1
    method: schema
    evidence_required: "ajv validate -s schema/skill.schema.json examples/AUTH_MODULE/skill.yaml AND sha256 of prompt.md == skill.execution.prompt_hash"
  - id: VS-2
    method: schema
    evidence_required: "ajv validate -s schema/plan.schema.json tasks/planned/TASK-2026-0001/plan.yaml"
  - id: VS-3
    method: schema
    evidence_required: "ajv validate -s schema/review.schema.json reviews/plan-reviews/PLAN-2026-0001/r1.yaml"
  - id: VS-4
    method: e2e
    evidence_required: "harness/e2e.sh runs: stub request -> planner -> reviewer -> executor -> validator -> archivist; exits 0 with artifacts present, state.jsonl chain verified, manifest hashes match files on disk"
  - id: VS-5
    method: observability
    evidence_required: "state/tasks.state.jsonl contains one transition entry per lifecycle change; count equals expected_transitions"
  - id: VS-6
    method: unit
    evidence_required: "dependency-graph cycle-detection test on synthetic plans returns expected_set"
  - id: VS-7
    method: integration
    evidence_required: "hash-chain verifier walks state/tasks.state.jsonl from genesis; every entry.prev_hash matches sha256(prior line); fail on first mismatch"
  - id: VS-8
    method: integration
    evidence_required: "replay harness: re-run TASK-X with same seed/prompt_hash/model_version; artifact sha256 set MUST equal original when execution.reproducibility.deterministic == true"
  - id: VS-9
    method: integration
    evidence_required: "lock contention harness: 50 concurrent agents racing on same task_id produce exactly one winner; losers see EEXIST; verified across 1000 trials"
```

## Risks

```yaml
risks:
  - {id: R-101, scenario: "Schema drift breaks downstream agents", likelihood: medium, impact: high,     mitigation: "Semver schemas + migration ADRs; freeze prior versions in schema/_v<n>/", owner: agent:orchestrator}
  - {id: R-102, scenario: "Catalog indices go stale",              likelihood: high,   impact: medium,   mitigation: "Regenerate on every archivist pass; CI lint fails on stale catalog hash", owner: agent:archivist}
  - {id: R-103, scenario: "Lock contention on hot tasks",          likelihood: medium, impact: medium,   mitigation: "Lease TTL + first-writer-wins; orchestrator backoff", owner: agent:orchestrator}
  - {id: R-104, scenario: "Memory conflict accumulation",          likelihood: medium, impact: high,     mitigation: "Supersession chains + confidence-weighted resolution; audit log", owner: agent:archivist}
  - {id: R-105, scenario: "Hallucinated artifacts pass review",    likelihood: low,    impact: critical, mitigation: "Validator agent verifies file existence + hash + schema before any approval", owner: agent:validator}
```

## ADR

```yaml
adr:
  decision: "Adopt a schema-first, single-responsibility, append-only AI Skills Repository with explicit state machine and dedicated agent roles."
  drivers:
    - "Deterministic execution by autonomous agents"
    - "Low hallucination risk"
    - "Long-term maintainability without human intervention"
    - "Scalability to thousands of tasks and hundreds of skills"
  alternatives:
    - {name: "Free-form markdown skills with prose dependencies", rejected_because: "Non-deterministic; agents must infer; ambiguity grows with scale"}
    - {name: "Single monolithic state file", rejected_because: "Concurrency hot spot; violates single-responsibility; high blast radius for corruption"}
    - {name: "Embed reviews and execution logs inside plans", rejected_because: "Violates Rule 4 (single responsibility); mixes mutable and immutable concerns"}
    - {name: "Database-backed (Postgres) primary store with no filesystem layout", rejected_because: "Hostile to git diff/review, prevents direct human inspection of skills and plans, couples small-scale deployments to a DB; we adopt DB as an OPTIONAL coordinator backend (Section 6.1) rather than primary store"}
    - {name: "Vector-DB-only memory (no structured supersession)", rejected_because: "No deterministic conflict resolution; agents cannot rely on a canonical 'current' answer; auditability lost"}
  why_chosen: "The schema-first contract + state-machine lifecycle + role-isolated agents minimize ambiguity, enable parallelism, and provide auditability — the necessary conditions for an autonomous AI operations system."
  consequences:
    - "Every new skill incurs schema and template overhead — offset by reusability"
    - "Catalog regeneration becomes mandatory after archive passes"
    - "Tooling is needed for cycle detection, hallucination checks, and catalog rebuild"
  follow_ups:
    - "Implement schema validators (ajv) in ops/ci.yaml"
    - "Implement dependency-graph cycle detector"
    - "Implement catalog regenerator"
    - "Author bootstrap skills: PROJECT_SCAFFOLD, INTEGRATION_TEST, AUTH_MODULE"
    - "Author orchestrator routing for default agent roster"
```

## Pre-Mortem (3 Scenarios)

```yaml
pre_mortem:
  - scenario: "Six months in, agents produce plans that pass schema but are semantically empty (boilerplate)."
    likelihood: medium
    leading_indicators: ["plan reviews trending toward minimal score floor", "ADR alternatives field always shallow"]
    pre_emptive_mitigation: "Tighten reviewer prompt with concrete examples of shallow ADRs; raise min_score floor; add adversarial golden tests for planner skill."
  - scenario: "Memory grows unbounded; retrieval becomes slow and contradictory."
    likelihood: high
    leading_indicators: ["memory/index.yaml > 50k entries", "conflict resolution escalations rising"]
    pre_emptive_mitigation: "Enforce pruning policy in ops/retention.yaml; require confidence scoring; archive aggressively."
  - scenario: "Catalog indices diverge from on-disk truth after a partial archivist run."
    likelihood: medium
    leading_indicators: ["catalog hash mismatch in CI", "executors loading skills not present on disk"]
    pre_emptive_mitigation: "Catalog regeneration is transactional (write to temp + rename); CI lint blocks merges on stale hash."
```

## Expanded Test Plan

```yaml
expanded_test_plan:
  unit:
    - schema validators for every *.schema.json against fixture files
    - dependency-graph cycle detection over synthetic plans
    - banned-phrase detector unit tests
  integration:
    - end-to-end: request → plan → review → execute → validate → archive on a stub skill
    - memory supersession chain across 3 superseding entries
    - blocker raise/unblock cycle
  e2e:
    - full pipeline with 3 skills composed: PROJECT_SCAFFOLD -> AUTH_MODULE -> INTEGRATION_TEST
    - parallel execution of 4 parallel_safe steps within one task
    - interrupted execution recovery: kill executor mid-step, verify resume from checkpoint
    - lock contention harness: 50 concurrent agents racing on same task_id; exactly one winner (1000 trials)
    - replay determinism: re-run TASK-X with pinned seed/prompt_hash/model_version produces identical artifact sha256 set
    - memory poisoning red-team: synthetic memory entry contains injection markers; planner output unaffected by sentinel block
  observability:
    - state/tasks.state.jsonl contains one entry per transition (count assertion)
    - logs/execution/<YYYY>/<MM>/<DD>/<task>.jsonl contains step_start + step_end per executed step
    - catalog hash in catalog/skills.index.yaml matches recomputed hash post-archivist
    - hash-chain verifier walks state.jsonl from genesis without break
    - signature verification on memory entries, locks, and skill releases passes on every load
```

## Changelog

```yaml
changelog:
  - {version: 1.0.0, change: "Initial system design", at: 2026-05-11}
  - version: 1.1.0
    change: "Critic-driven revision: defined task.schema.json + state-transition.schema.json + lock.schema.json (C-1); canonicalized execution-log path (C-2); fixed AC-004/AC-005 counts (M-1); added determinism fields params/seed/prompt_hash/model_version to skill schema (M-2); added Section 16 repo security with hash-chain, signing, memory-injection defense, supply chain, secrets envelope (M-3); extended review category enum, added cross-revision self-approval rule (M-4); named FS atomicity primitive O_CREAT|O_EXCL, added coordinator backends (SQLite WAL / Postgres / etcd) above 20 agents (M-5); split archivist into archivist + memory_writer + catalog_builder with transactional semantics (M-6); added CANCELLED state + lease_expired_reclaim transition; added new ACs AC-009/AC-010/AC-011; added VS-7/VS-8/VS-9; strengthened ADR alternatives (no more strawman); added R-106..R-110; expanded e2e test plan."
    at: 2026-05-11
```
