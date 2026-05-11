# Execution Breakdown & Skill Extraction — AI Skills Repository v1.2

```yaml
doc_id: SKILLS-REPO-EXEC-v1.2
sources:
  - .omc/plans/ai-skills-repository-system-design.md (v1.1.0)
  - .omc/plans/improvements-v1.2-rfc.md
  - .omc/plans/improvements-v1.2-normalized.yaml
target_version: v1.2.0
classification: execution_ready
audience: implementing_engineers + ai_executors
created: 2026-05-11
```

---

# 1. EXECUTION BREAKDOWN

## Phase 1 — Foundation (Schemas, Tooling, Repo Skeleton)

```yaml
phase_id: PH-1
goal: Establish the canonical contract layer (schemas) and the validation tooling before any agent or skill code is written.
duration_estimate: 5-7 engineer-days
exit_criteria:
  - All 13 schemas in schema/ validate against draft-2020-12 meta-schema
  - tools/validate-all-schemas --strict exits 0 on empty fixtures
  - Repo tree matches ops/repository-structure.tree.lock
  - CI green on a stub PR
tasks:
  - T-101 Initialize repository skeleton (13 folders + 3 files)
  - T-102 Author schema/skill.schema.json (parent §2.1 + M-2 determinism fields)
  - T-103 Author schema/plan.schema.json (parent §4.3 + ralplan_dr in required)
  - T-104 Author schema/review.schema.json (parent §5.2 + extended category enum from M-4)
  - T-105 Author schema/execution-log.schema.json (parent §6.3)
  - T-106 Author schema/artifact-manifest.schema.json (parent §6.4 + tags/signature)
  - T-107 Author schema/memory-entry.schema.json (parent §8.1 + extended status enum from N-6)
  - T-108 Author schema/task.schema.json (parent §3.4)
  - T-109 Author schema/state-transition.schema.json (parent §3.5 + hash chain)
  - T-110 Author schema/lock.schema.json (parent §3.6 + atomicity primitive)
  - T-111 Author schema/validation.schema.json (I-2)
  - T-112 Author schema/routing.schema.json (I-2)
  - T-113 Author schema/request.schema.json (gap closure)
  - T-114 Author schema/pipeline-event.schema.json (N-1)
  - T-115 Stand up ajv-based validator harness tools/validate-all-schemas
  - T-116 Implement tools/verify-tree against ops/repository-structure.tree.lock
  - T-117 CI pipeline scaffolding (ops/ci.yaml + GitHub Actions or equivalent)
  - T-118 Add VERSION + .repo-meta.yaml with schema_version
```

## Phase 2 — Core Implementation (State Machine, Agents, Memory)

```yaml
phase_id: PH-2
goal: Implement the runtime: state machine, lock manager, agent runtimes for the six roles, memory writer with supersession markers, lifecycle transitions.
duration_estimate: 12-18 engineer-days
exit_criteria:
  - tools/verify-state-machine returns 11 reachable states with no orphans
  - Lock acquire/renew/reclaim primitives pass the 50-agent 1000-trial contention harness
  - memory_writer enforces append-only outside .staging/ and emits supersession markers
  - Agent runtimes for planner, executor, reviewer, validator, archivist, memory_writer, catalog_builder, orchestrator load schema and produce valid output
tasks:
  - T-201 Implement state machine (FSM) covering 11 states + transitions (parent §3.1 + N-3 CANCELLED)
  - T-202 Implement hash-chained state.jsonl writer (sha256 prev_hash + ed25519 signature)
  - T-203 Implement tools/verify-chain (chain integrity walker)
  - T-204 Implement lock manager (O_CREAT|O_EXCL + lease + renewal + reclaim)
  - T-205 Implement coordinator backend abstraction (FS / SQLite WAL / Postgres advisory / etcd) per agent-count threshold
  - T-206 Implement agent identity + ed25519 keypair management (ops/keys/)
  - T-207 Build planner agent runtime + planner.prompt.md + planner skill bootstrap
  - T-208 Build reviewer agent runtime + reviewer.prompt.md + self_approval_rule enforcement (N-2)
  - T-209 Build executor agent runtime + executor.prompt.md + claim/lease integration
  - T-210 Build validator agent runtime + validator.prompt.md + hallucination/fake-completion detectors
  - T-211 Build archivist agent runtime + archivist.prompt.md (no longer writes memory/catalog)
  - T-212 Build memory_writer agent runtime + transactional .staging/ writes + supersession markers (I-4)
  - T-213 Build catalog_builder agent runtime + transactional .staging/ regenerator
  - T-214 Build orchestrator agent runtime + routing.yaml consumer + parallelism budgets
  - T-215 Implement archivist -> memory_writer -> catalog_builder pipeline transport (N-1) with .ack/timeout
  - T-216 Implement memory append-only enforcement + tools/verify-append-only
  - T-217 Implement supersession-chain reader algorithm + tools/verify-supersession-chains
  - T-218 Implement skill loader with prompt_hash verification + signature check
  - T-219 Implement secrets envelope (skill.secrets declaration + scoped env injection + log redaction) (N-5)
  - T-220 Implement memory prompt-injection sentinel block wrapper (§16.4)
```

## Phase 3 — Integration (E2E Flow + Bootstrap Skills + Replay)

```yaml
phase_id: PH-3
goal: Wire the runtime end-to-end. Ship the three bootstrap skills. Prove replay determinism. Prove parallel execution.
duration_estimate: 8-12 engineer-days
exit_criteria:
  - harness/e2e.sh runs request -> plan -> review -> execute -> validate -> archive on a stub skill and exits 0
  - Replay harness produces byte-identical artifact sha256 set on second run
  - Three bootstrap skills (PROJECT_SCAFFOLD, AUTH_MODULE, INTEGRATION_TEST) chain through the pipeline
  - 4 parallel_safe steps execute concurrently within one task
  - Interrupted-execution recovery resumes from last checkpoint
tasks:
  - T-301 Build harness/e2e.sh runner
  - T-302 Build replay harness tools/replay-bench (seed + prompt_hash + model_version pinned)
  - T-303 Implement key rotation policy with pubkey retention (N-4) and signature exclusion from determinism hash
  - T-304 Implement Section 17 glossary + planner-time time-bound invariant check (I-3 + AC-014)
  - T-305 Implement step-level checkpointing in state/checkpoints/<task_id>/<step_id>.yaml
  - T-306 Implement parallel-step scheduler with edge-aware concurrency
  - T-307 Implement blocker raise/unblock cycle and tasks/blocked/ flow
  - T-308 Author skill PROJECT_SCAFFOLD@1.0.0 (skill.yaml + prompt.md + validation.yaml + tests)
  - T-309 Author skill AUTH_MODULE@1.0.0
  - T-310 Author skill INTEGRATION_TEST@1.0.0
  - T-311 Wire orchestration/routing.yaml to route each skill to executor with model_hint pin
  - T-312 Build skill release pipeline (sign + verify + golden-test + catalog refresh)
  - T-313 End-to-end golden test: scaffold -> auth -> integration-test composed pipeline
  - T-314 Build inbox auth (signed request.yaml submission)
```

## Phase 4 — Hardening (CI, Benchmarks, Security, Edge Cases)

```yaml
phase_id: PH-4
goal: Lock down quality with CI invariants, performance budgets, security checks, and adversarial fixtures.
duration_estimate: 6-10 engineer-days
exit_criteria:
  - All 14 acceptance_jobs pass on main
  - ci-self-check-ac-job-binding green
  - bench-sig-verify within target (cold 5s/1k, hot 1s/1k)
  - bench-catalog-regen within target at 10k tasks
  - All adversarial fixtures behave per spec
tasks:
  - T-401 Implement ci-self-check-ac-job-binding meta-job (I-5)
  - T-402 Register all 14 acceptance_jobs in ops/ci.yaml (I-5)
  - T-403 Build tools/sig-verify-bench + bench-sig-verify CI job (I-1)
  - T-404 Build tools/catalog-regen-bench + bench-catalog-regen CI job (I-1)
  - T-405 Build tools/verify-time-bounds + ac014 job (I-3)
  - T-406 Build tools/render-ac-report (per-AC evidence HTML)
  - T-407 Adversarial fixture: forged-marker supersession test (I-4)
  - T-408 Adversarial fixture: prompt-injection via memory.content (§16.4)
  - T-409 Adversarial fixture: budget-violation plan rejection (I-3)
  - T-410 Adversarial fixture: lock contention 50 agents x 1000 trials
  - T-411 Adversarial fixture: tampered state.jsonl entry (chain verifier red-team)
  - T-412 Implement banned-phrase + fake-completion detector for validator
  - T-413 Implement ops/retention.yaml + memory pruning job
  - T-414 Implement cost/budget enforcement (task.budget.max_tokens / max_cost_usd / max_wall_minutes)
  - T-415 Implement schema migration tooling + schema/_v<n>/ retention
  - T-416 Implement deprecation pipeline for skills (status=deprecated -> KI- entry)
```

---

# 2. TASK LIST (DETAILED)

```yaml
task_table:
  - {id: T-101, description: "Initialize repo skeleton (13 folders + 3 files)",                            files: [VERSION, .repo-meta.yaml, README.md, "schema/**", "skills/**", "templates/**", "prompts/**", "tasks/**", "artifacts/**", "reviews/**", "logs/**", "memory/**", "orchestration/**", "state/**", "catalog/**", "ops/**"], dependencies: [],                       complexity: Low}
  - {id: T-102, description: "schema/skill.schema.json with determinism fields",                          files: [schema/skill.schema.json],                  dependencies: [T-101], complexity: Medium}
  - {id: T-103, description: "schema/plan.schema.json with ralplan_dr in required",                       files: [schema/plan.schema.json],                   dependencies: [T-101], complexity: Medium}
  - {id: T-104, description: "schema/review.schema.json with extended category enum",                    files: [schema/review.schema.json],                 dependencies: [T-101], complexity: Low}
  - {id: T-105, description: "schema/execution-log.schema.json",                                          files: [schema/execution-log.schema.json],          dependencies: [T-101], complexity: Low}
  - {id: T-106, description: "schema/artifact-manifest.schema.json with tags+signature",                  files: [schema/artifact-manifest.schema.json],      dependencies: [T-101], complexity: Low}
  - {id: T-107, description: "schema/memory-entry.schema.json with quarantined+pending_review",           files: [schema/memory-entry.schema.json],           dependencies: [T-101], complexity: Low}
  - {id: T-108, description: "schema/task.schema.json (lifecycle wrapper, 11 states, CANCELLED)",         files: [schema/task.schema.json],                   dependencies: [T-101], complexity: Medium}
  - {id: T-109, description: "schema/state-transition.schema.json with prev_hash + signature",            files: [schema/state-transition.schema.json],       dependencies: [T-101], complexity: Medium}
  - {id: T-110, description: "schema/lock.schema.json",                                                    files: [schema/lock.schema.json],                   dependencies: [T-101], complexity: Low}
  - {id: T-111, description: "schema/validation.schema.json (I-2)",                                       files: [schema/validation.schema.json],             dependencies: [T-101, T-102], complexity: Medium}
  - {id: T-112, description: "schema/routing.schema.json (I-2)",                                          files: [schema/routing.schema.json],                dependencies: [T-101, T-102], complexity: Medium}
  - {id: T-113, description: "schema/request.schema.json",                                                files: [schema/request.schema.json],                dependencies: [T-101], complexity: Low}
  - {id: T-114, description: "schema/pipeline-event.schema.json (N-1)",                                   files: [schema/pipeline-event.schema.json],         dependencies: [T-101], complexity: Low}
  - {id: T-115, description: "tools/validate-all-schemas harness (ajv)",                                  files: [tools/validate-all-schemas, package.json],  dependencies: [T-102..T-114], complexity: Low}
  - {id: T-116, description: "tools/verify-tree against repository-structure.tree.lock",                  files: [tools/verify-tree, ops/repository-structure.tree.lock], dependencies: [T-101], complexity: Low}
  - {id: T-117, description: "CI scaffolding (ops/ci.yaml, .github/workflows)",                           files: [ops/ci.yaml, .github/workflows/main.yml],   dependencies: [T-115, T-116], complexity: Medium}
  - {id: T-118, description: "VERSION + .repo-meta.yaml",                                                 files: [VERSION, .repo-meta.yaml],                  dependencies: [T-101], complexity: Low}
  - {id: T-201, description: "FSM (11 states + transitions + CANCELLED + lease_expired_reclaim)",        files: [src/state_machine/fsm.py],                  dependencies: [T-108, T-109], complexity: High}
  - {id: T-202, description: "Hash-chained state.jsonl writer with ed25519",                              files: [src/state_machine/writer.py, src/crypto/sig.py], dependencies: [T-109, T-206], complexity: High}
  - {id: T-203, description: "tools/verify-chain",                                                        files: [tools/verify-chain],                        dependencies: [T-202], complexity: Medium}
  - {id: T-204, description: "Lock manager (O_CREAT|O_EXCL + lease + renew + reclaim)",                  files: [src/locks/fs_lock.py],                      dependencies: [T-110], complexity: High}
  - {id: T-205, description: "Coordinator backend abstraction (FS|SQLite|PG|etcd)",                       files: [src/locks/backends/*.py],                   dependencies: [T-204], complexity: High}
  - {id: T-206, description: "Agent identity + keypair management",                                       files: [src/crypto/keys.py, ops/keys/],             dependencies: [T-101], complexity: Medium}
  - {id: T-207, description: "Planner agent runtime + prompt + bootstrap skill",                         files: [src/agents/planner.py, prompts/system/planner.prompt.md, skills/PLANNER_CORE/], dependencies: [T-103, T-115], complexity: High}
  - {id: T-208, description: "Reviewer agent runtime + self_approval_rule enforcement",                   files: [src/agents/reviewer.py, prompts/system/reviewer.prompt.md], dependencies: [T-104, T-201], complexity: Medium}
  - {id: T-209, description: "Executor agent runtime + claim integration",                                files: [src/agents/executor.py, prompts/system/executor.prompt.md], dependencies: [T-204, T-202], complexity: High}
  - {id: T-210, description: "Validator agent runtime + hallucination/fake-completion detectors",         files: [src/agents/validator.py, src/detectors/*.py, prompts/system/validator.prompt.md], dependencies: [T-104, T-218], complexity: High}
  - {id: T-211, description: "Archivist agent runtime (no longer writes memory/catalog)",                 files: [src/agents/archivist.py, prompts/system/archivist.prompt.md], dependencies: [T-201, T-215], complexity: Medium}
  - {id: T-212, description: "Memory writer + .staging/ + supersession markers",                          files: [src/agents/memory_writer.py, src/memory/marker.py], dependencies: [T-107, T-215], complexity: High}
  - {id: T-213, description: "Catalog builder + .staging/ + atomic regen",                                files: [src/agents/catalog_builder.py],             dependencies: [T-115, T-215], complexity: Medium}
  - {id: T-214, description: "Orchestrator + routing.yaml consumer + parallelism budgets",                files: [src/agents/orchestrator.py, prompts/system/orchestrator.prompt.md], dependencies: [T-112, T-204], complexity: High}
  - {id: T-215, description: "Pipeline event transport (filesystem-based, polling/inotify) + ack",        files: [src/pipeline/transport.py],                 dependencies: [T-114], complexity: High}
  - {id: T-216, description: "tools/verify-append-only memory/",                                          files: [tools/verify-append-only],                  dependencies: [T-212], complexity: Low}
  - {id: T-217, description: "Supersession chain reader + tools/verify-supersession-chains",              files: [src/memory/reader.py, tools/verify-supersession-chains], dependencies: [T-212], complexity: Medium}
  - {id: T-218, description: "Skill loader with prompt_hash + signature verification",                    files: [src/skills/loader.py],                      dependencies: [T-102, T-206], complexity: Medium}
  - {id: T-219, description: "Secrets envelope (decl + injection + redaction)",                           files: [src/secrets/envelope.py, src/logging/redactor.py], dependencies: [T-102], complexity: Medium}
  - {id: T-220, description: "Memory prompt-injection sentinel block wrapper",                            files: [src/memory/sentinel.py],                    dependencies: [T-217], complexity: Low}
  - {id: T-301, description: "harness/e2e.sh full pipeline runner",                                       files: [harness/e2e.sh],                            dependencies: [T-201..T-220], complexity: Medium}
  - {id: T-302, description: "tools/replay-bench (deterministic re-run)",                                 files: [tools/replay-bench],                        dependencies: [T-218, T-303], complexity: Medium}
  - {id: T-303, description: "Key rotation + pubkey retention + signature exclusion from artifact hash",  files: [src/crypto/rotation.py],                    dependencies: [T-206], complexity: High}
  - {id: T-304, description: "Section 17 glossary + planner-time time-bound invariant",                   files: [src/planner/invariants.py, schema/skill.schema.json, schema/task.schema.json, schema/lock.schema.json], dependencies: [T-102, T-108, T-110], complexity: Medium}
  - {id: T-305, description: "Step-level checkpointing",                                                  files: [src/checkpoints/writer.py],                 dependencies: [T-201], complexity: Medium}
  - {id: T-306, description: "Parallel-step scheduler",                                                   files: [src/scheduler/parallel.py],                 dependencies: [T-214], complexity: High}
  - {id: T-307, description: "Blocker raise/unblock + tasks/blocked/",                                    files: [src/blockers/manager.py],                   dependencies: [T-201], complexity: Medium}
  - {id: T-308, description: "Skill PROJECT_SCAFFOLD@1.0.0",                                              files: [skills/PROJECT_SCAFFOLD/],                  dependencies: [T-218], complexity: Medium}
  - {id: T-309, description: "Skill AUTH_MODULE@1.0.0",                                                   files: [skills/AUTH_MODULE/],                       dependencies: [T-218, T-308], complexity: High}
  - {id: T-310, description: "Skill INTEGRATION_TEST@1.0.0",                                              files: [skills/INTEGRATION_TEST/],                  dependencies: [T-218, T-309], complexity: Medium}
  - {id: T-311, description: "orchestration/routing.yaml wired to skills",                                files: [orchestration/routing.yaml],                dependencies: [T-112, T-308, T-309, T-310], complexity: Low}
  - {id: T-312, description: "Skill release pipeline (sign + verify + golden + catalog refresh)",         files: [tools/release-skill, .github/workflows/release.yml], dependencies: [T-218, T-213], complexity: High}
  - {id: T-313, description: "Composed pipeline golden test",                                             files: [tests/golden/pipeline-composed/],           dependencies: [T-308, T-309, T-310], complexity: Medium}
  - {id: T-314, description: "Inbox auth (signed request.yaml)",                                          files: [src/inbox/auth.py, schema/request.schema.json], dependencies: [T-113, T-206], complexity: Medium}
  - {id: T-401, description: "ci-self-check-ac-job-binding meta-job",                                     files: [tools/verify-ac-job-binding, ops/ci.yaml],  dependencies: [T-117], complexity: Medium}
  - {id: T-402, description: "Register all 14 acceptance_jobs in ops/ci.yaml",                            files: [ops/ci.yaml],                               dependencies: [T-115..T-117], complexity: Low}
  - {id: T-403, description: "tools/sig-verify-bench + CI job",                                           files: [tools/sig-verify-bench, ops/ci.yaml],       dependencies: [T-202, T-206], complexity: Medium}
  - {id: T-404, description: "tools/catalog-regen-bench + CI job",                                       files: [tools/catalog-regen-bench, ops/ci.yaml],    dependencies: [T-213], complexity: Medium}
  - {id: T-405, description: "tools/verify-time-bounds (AC-014)",                                         files: [tools/verify-time-bounds],                  dependencies: [T-304], complexity: Low}
  - {id: T-406, description: "tools/render-ac-report",                                                    files: [tools/render-ac-report],                    dependencies: [T-401, T-402], complexity: Medium}
  - {id: T-407, description: "Adversarial fixture: forged-marker supersession",                           files: [tests/adversarial/memory-supersession/forged-marker/], dependencies: [T-217], complexity: Low}
  - {id: T-408, description: "Adversarial fixture: prompt-injection via memory.content",                  files: [tests/adversarial/memory-injection/],       dependencies: [T-220], complexity: Medium}
  - {id: T-409, description: "Adversarial fixture: budget-violation plan",                                files: [tests/adversarial/budget-violation/],       dependencies: [T-304], complexity: Low}
  - {id: T-410, description: "Lock contention 50 agents x 1000 trials harness",                           files: [tests/contention/harness.py],               dependencies: [T-204], complexity: High}
  - {id: T-411, description: "Tampered state.jsonl chain verifier red-team",                              files: [tests/adversarial/state-chain/],            dependencies: [T-203], complexity: Low}
  - {id: T-412, description: "Banned-phrase + fake-completion detector",                                  files: [src/detectors/banned_phrase.py],            dependencies: [T-210], complexity: Low}
  - {id: T-413, description: "ops/retention.yaml + memory pruning job",                                   files: [ops/retention.yaml, tools/prune-memory],    dependencies: [T-212], complexity: Medium}
  - {id: T-414, description: "Cost/budget enforcement (tokens + $ + wall_minutes)",                       files: [src/budget/enforcer.py],                    dependencies: [T-108, T-214], complexity: Medium}
  - {id: T-415, description: "Schema migration tooling + schema/_v<n>/",                                  files: [tools/migrate-schema, schema/_v<n>/],       dependencies: [T-115], complexity: High}
  - {id: T-416, description: "Skill deprecation pipeline",                                                files: [tools/deprecate-skill],                     dependencies: [T-312], complexity: Medium}
critical_path:
  - T-101 -> T-102 -> T-108 -> T-109 -> T-201 -> T-202 -> T-209 -> T-301
total_tasks: 56
estimated_total_engineer_days: 31_to_47
```

---

# 3. IMPLEMENTATION PLAN (STEP-BY-STEP)

```yaml
implementation_plan:
  step_1:
    title: "Bootstrap repo + meta files"
    actions:
      - "mkdir all 13 folders + ops/keys/.cache/ + memory/.staging/ + catalog/.staging/"
      - "git init; commit empty .gitkeep per folder"
      - "Write VERSION=1.2.0-dev"
      - "Write .repo-meta.yaml with schema_version: 1"
      - "Write ops/repository-structure.tree.lock by running `tree -L 1 > ops/repository-structure.tree.lock`"
  step_2:
    title: "Author canonical schemas (13)"
    actions:
      - "For each schema in [skill, plan, review, execution-log, artifact-manifest, memory-entry, task, state-transition, lock, validation, routing, request, pipeline-event]: copy schema body from parent plan §3/§2/§4/§5/§6/§8 and improvements RFC into schema/<name>.schema.json"
      - "Run npx ajv compile -s schema/*.schema.json — MUST succeed before commit"
      - "Add ajv as a dev dependency (npm i -D ajv ajv-formats ajv-cli)"
  step_3:
    title: "Stand up validators"
    actions:
      - "tools/validate-all-schemas: iterates schema/*.schema.json, validates fixtures under tests/fixtures/<schema-name>/"
      - "tools/verify-tree: compares actual tree -L 1 output to ops/repository-structure.tree.lock; fail on diff"
      - "ops/ci.yaml.jobs adds: ci-schema-all, ac004-tree-structure-validate"
  step_4:
    title: "Implement crypto primitives"
    actions:
      - "src/crypto/sig.py: ed25519 sign/verify (use PyNaCl or libsodium binding); key cache at ops/keys/.cache/"
      - "src/crypto/keys.py: load agent keypair from KMS (or local keyring for dev); never commit private keys"
      - "src/crypto/rotation.py: rotate-keys command; old pubkeys retained in ops/keys/_archive/<date>/"
  step_5:
    title: "Implement state machine + chain"
    actions:
      - "src/state_machine/fsm.py: enum States, transitions table, transition(task_id, event, actor, evidence)"
      - "src/state_machine/writer.py: append_transition() computes entry_hash over canonical-JSON(entry minus entry_hash AND signature); signs; appends to state/tasks.state.jsonl with O_APPEND+fdatasync"
      - "tools/verify-chain: walks file; verifies prev_hash chain + signature; emits PASS/FAIL"
      - "Add ac010-state-chain-verify CI job"
  step_6:
    title: "Implement lock manager"
    actions:
      - "src/locks/fs_lock.py: acquire(task_id) -> open(path, O_CREAT|O_EXCL|O_WRONLY, 0o600), write lock body + ed25519 sig, fsync dir; on EEXIST return NotAcquired"
      - "renew(task_id): write to .renew file then atomic rename to <task>.lock"
      - "reclaim(task_id): on expired lease, write state-transition lease_expired_reclaim, replace lock atomically"
      - "src/locks/backends/sqlite.py: BEGIN IMMEDIATE + UNIQUE(task_id) table claims"
      - "src/locks/backends/postgres.py: pg_advisory_xact_lock(hashtext(task_id))"
      - "src/locks/backends/etcd.py: PUT key=claims/<task_id> compare-and-set on createRevision==0"
      - "Selector reads agent_count from ops/ci.yaml; threshold table from §13 scale_thresholds"
  step_7:
    title: "Build agent runtimes"
    actions:
      - "src/agents/<role>.py: each agent has main_loop() that reads inbox -> claim task -> load prompt -> render with allowed context -> emit output -> sign"
      - "Allowed/forbidden actions enforced via filesystem ACLs (chmod) and a thin Python `permissions.check(path, role)` wrapper"
      - "Prompts at prompts/system/<role>.prompt.md — include ROLE / CONTRACT / INPUTS / PROCESS / OUTPUTS / FORBIDDEN"
      - "Each agent emits a step_start log line with prompt_hash + model_version; step_end with artifact hashes"
  step_8:
    title: "Memory writer with supersession markers"
    actions:
      - "src/agents/memory_writer.py: write_entry(type, content) -> render entry yaml -> write to memory/.staging/<entry_id>.yaml.tmp -> fsync -> atomic rename to memory/<type>/<entry_id>.yaml"
      - "For supersession: write_supersession(old_id, new_id) -> create batch manifest memory/.staging/<batch_id>.batch.yaml listing both files -> atomic rename batch -> rename individual files"
      - "src/memory/reader.py: read_current(entry_id) -> walk supersession markers, verify signatures"
      - "tools/verify-append-only: scans memory/ for files modified after creation; allowed only inside .staging/"
      - "tools/verify-supersession-chains: scans markers for chain integrity; orphan markers fail"
  step_9:
    title: "Pipeline event transport"
    actions:
      - "src/pipeline/transport.py: send(target, event) -> write to orchestration/pipeline/<event_id>.yaml + atomic rename"
      - "Receiver: inotify watch on orchestration/pipeline/; or 250ms poll fallback"
      - "ack(event_id) -> write orchestration/pipeline/.ack/<event_id>.yaml"
      - "Sender waits for ack with timeout = lease_ttl_seconds * 0.5; on timeout raise blocker"
  step_10:
    title: "Skill loader + bootstrap skills"
    actions:
      - "src/skills/loader.py: load(skill_ref@version) -> ajv validate skill.yaml -> sha256(prompt.md) must equal skill.execution.prompt_hash -> verify ed25519 sig of skill.yaml against ops/keys/<author>.pub -> return loaded skill"
      - "Author skills/PROJECT_SCAFFOLD/: skill.yaml + prompt.md + validation.yaml + dependencies.yaml + examples/ + tests/golden/ + CHANGELOG.md"
      - "Repeat for AUTH_MODULE and INTEGRATION_TEST"
      - "tools/release-skill: compute prompt_hash; ed25519 sign skill.yaml; run golden tests; on green push catalog refresh signal to catalog_builder"
  step_11:
    title: "Replay determinism"
    actions:
      - "tools/replay-bench: re-runs a completed task with the same seed/prompt_hash/model_version; computes artifact sha256 set; compares to original (excluding signature bytes per N-4 rule)"
      - "Add ac009-replay-determinism CI job (nightly)"
  step_12:
    title: "CI integration"
    actions:
      - "Author ops/ci.yaml.acceptance_jobs[] with all 14 AC-to-job bindings (I-5)"
      - "Author ops/ci.yaml.jobs[] with ci-schema-all, ci-xref-skill-validators, ci-self-check-ac-job-binding, ci-self-check-time-bounds, ci-lint-job-names, ci-memory-append-only, ci-memory-supersession-chain, bench-sig-verify, bench-catalog-regen, ac-evidence-report"
      - "Wire jobs into .github/workflows/main.yml (triggers: push, pull_request) and release.yml (nightly)"
      - "Implement tools/verify-ac-job-binding: parse ops/ci.yaml.acceptance_jobs + parent plan AC block; assert set equality and command equality"
  step_13:
    title: "Adversarial fixtures + hardening"
    actions:
      - "Author each tests/adversarial/<scenario>/ with input + expected error"
      - "Each fixture wired to a CI assertion that the system fails the right way"
api_endpoints:
  note: "Repo is filesystem-first; there are no HTTP endpoints in v1. If a control plane is added later, propose at v1.3."
config_changes:
  ops/ci.yaml:
    new_blocks: [acceptance_jobs, jobs, scale_thresholds_observability]
  .repo-meta.yaml:
    schema_version: 1
  ops/retention.yaml:
    new_keys: [memory_archive_window_days, schema_v_retention_window_days, log_rotation_monthly]
```

---

# 4. ARCHITECTURE MAPPING

```yaml
feature_module_service_map:
  - feature: Schema-driven contracts
    module: schema/
    service: validator
    data_source: schema/*.schema.json
    flow: agent -> tools/validate-all-schemas -> ajv -> pass/fail
  - feature: Lifecycle state machine
    module: src/state_machine/
    service: orchestrator (read) + every agent (write transitions)
    data_source: state/tasks.state.jsonl
    flow: agent transition() -> append-with-hash -> sign -> append to JSONL
  - feature: Task ownership
    module: src/locks/
    service: orchestrator + executor
    data_source: orchestration/claims/<task_id>.lock (FS) OR SQLite/PG/etcd table
    flow: executor claim() -> backend acquire -> heartbeat renew() -> on expiry reclaim
  - feature: Planning
    module: src/agents/planner.py + skills/PLANNER_CORE/
    service: planner agent
    data_source: tasks/inbox/, memory/index.yaml, catalog/skills.index.yaml
    flow: inbox request -> planner reads memory + skills -> emits plan.yaml + plan.md
  - feature: Plan review
    module: src/agents/reviewer.py
    service: reviewer agent
    data_source: tasks/planned/<id>/plan.yaml
    flow: orchestrator routes to reviewer (NOT same agent_id as planner) -> emit review.yaml -> approve/revise/reject
  - feature: Execution
    module: src/agents/executor.py
    service: executor agent
    data_source: skills/<id>/, approved plan.yaml, prior artifacts
    flow: claim -> for each step: load skill, run prompt, emit artifact, append log, run validators
  - feature: Output validation
    module: src/agents/validator.py + src/detectors/
    service: validator agent
    data_source: artifacts/by-task/<id>/manifest.yaml
    flow: validator runs schema + command + golden_diff + hallucination + fake-completion -> emit review.yaml
  - feature: Archival pipeline
    module: src/agents/archivist.py + src/agents/memory_writer.py + src/agents/catalog_builder.py
    service: archivist + memory_writer + catalog_builder (sequenced)
    data_source: approved output review + manifest + skill memory_updates
    flow: archivist writes summary -> sends pipeline event -> memory_writer appends entries + markers -> sends event -> catalog_builder regenerates indices -> archivist transitions task to ARCHIVED
  - feature: Memory
    module: src/agents/memory_writer.py + src/memory/
    service: memory_writer agent
    data_source: memory/{decisions,known-issues,reusable-knowledge,conventions}/
    flow: archivist event -> memory_writer transactional write to .staging/ -> atomic rename -> update memory/index.yaml
  - feature: Catalog
    module: src/agents/catalog_builder.py
    service: catalog_builder agent
    data_source: catalog/{skills,artifacts,memory,dependency-graph}.index.yaml
    flow: archivist event -> regenerate indices in catalog/.staging/ -> atomic rename -> publish ops/.catalog-hash
  - feature: Security envelope
    module: src/crypto/ + src/secrets/ + src/memory/sentinel.py
    service: all agents (read/load) + memory_writer (sign)
    data_source: ops/keys/, secrets provider, memory entries
    flow: load -> verify signature -> if memory_read: wrap content in sentinel block -> render
  - feature: Replay
    module: tools/replay-bench
    service: dev tool (nightly CI)
    data_source: prior task state + artifacts
    flow: load prior plan -> pin seed/prompt_hash/model_version -> re-execute -> diff artifact sha256 set
flow_to_api:
  note: "Filesystem-first design; flows are file operations not HTTP APIs."
  primary_flows:
    - {name: claim_task,           op: fs_exclusive_create, path: orchestration/claims/<task_id>.lock}
    - {name: emit_plan,            op: fs_write_then_rename, path: tasks/planned/<id>/plan.yaml}
    - {name: emit_review,          op: fs_write, path: reviews/plan-reviews/<id>/<rev>.yaml}
    - {name: write_artifact,       op: fs_write + sha256, path: artifacts/by-task/<id>/outputs/<step>/...}
    - {name: append_state_line,    op: fs_append + hash_chain, path: state/tasks.state.jsonl}
    - {name: write_memory_entry,   op: fs_staging + rename + sig, path: memory/<type>/<entry_id>.yaml}
    - {name: regen_catalog,        op: staging + rename, path: catalog/*.index.yaml}
```

---

# 5. SKILL EXTRACTION

```yaml
core_skills:
  - "JSON Schema (draft 2020-12): authoring, validating, semver migrations, pattern/regex, $ref"
  - "YAML structured authoring: anchors, tags, deterministic ordering"
  - "Python (or TS) backend service writing: async loops, file I/O with O_EXCL/O_APPEND/fsync, atomic rename pattern"
  - "Unix filesystem semantics: POSIX, NFS limitations, directory fsync, inotify, atomic rename"
  - "Cryptography: ed25519 sign/verify, sha256 hashing, hash-chain construction, constant-time verification"
  - "Finite state machines: transition tables, reachability analysis, deadlock detection"
  - "Git workflow + semver: discipline for schema/skill versioning, frozen prior versions"
  - "CI authoring: GitHub Actions / GitLab CI / equivalent; required status checks; matrix builds"
  - "Testing: golden tests, adversarial fixtures, property-based testing"

advanced_skills:
  - "Distributed coordination primitives: leases, advisory locks, hash-chained logs (Merkle-ish), CAS semantics"
  - "Database advisory locks (Postgres pg_advisory_xact_lock) + SQLite WAL concurrency"
  - "etcd watch + compare-and-set transactional KV"
  - "Prompt engineering: system/user separation, sentinel blocks, prompt injection defenses"
  - "Multi-agent system design: role isolation, allowed/forbidden actions, signed messages"
  - "Schema migration strategy: parallel-version retention, ADR-driven bumps, backward compatibility"
  - "Performance engineering: cold/hot cache benchmarking, signature verify cost amortization"
  - "Determinism engineering: seed pinning, prompt hashing, model snapshot pinning, signature exclusion from artifact hash"

system_design_skills:
  - "Single-responsibility folder partitioning + cross-write forbidden zones"
  - "Append-only event log design with cryptographic provenance"
  - "Content-addressed storage (artifacts/by-hash/) + symlinked task views"
  - "Transactional file writes via temp + atomic rename"
  - "Producer/consumer pipelines without a message bus (filesystem + ack files)"
  - "DAG construction + cycle detection on task graphs"
  - "Capacity planning: bottleneck table with target/hard_max + threshold-based backend selection"
  - "Audit-by-design: every state transition writeable, queryable, signed"

operational_skills:
  - "CI pipeline ownership: job naming conventions, required checks, structured logs"
  - "Observability authoring: structured JSONL logs, audit indices, correlation IDs"
  - "Secrets management: KMS integration, never-commit policy, log redaction filters"
  - "Key rotation lifecycle: pubkey retention, rotation runbook"
  - "Incident response: hash-chain tamper detection, replay forensics, memory quarantine"
  - "Capacity benchmarking: cold-cache and hot-cache regimes, p99 measurement"
  - "Retention/pruning policy authoring"

domain_specific_skills:
  - "LLM agent orchestration: planner/reviewer/executor/validator role separation, context budgets"
  - "Anti-hallucination detectors: file existence checks, symbol grep, banned-phrase scanners"
  - "Reproducible LLM execution: seed + temperature + top_p + model version pinning"
  - "ADR (Architecture Decision Record) authoring + RALPLAN-DR deliberation structure"
```

---

# 6. SKILL GAP ANALYSIS

```yaml
assumed_skills:
  - basic_python_or_typescript
  - git fundamentals
  - reading and writing YAML
  - CI conceptually understood (run X on push)

likely_gaps_for_junior:
  - "Cryptographic chain-of-custody: hash-chain construction, signature verification math, what 'constant-time' means and why"
  - "POSIX atomicity model: when rename() is atomic, when fsync is required, NFS pitfalls"
  - "Append-only log semantics: why mutating status= breaks the invariant; what makes a write 'destructive'"
  - "Prompt injection: how an attacker uses memory content to subvert downstream prompts; sentinel block isolation"
  - "JSON Schema advanced: conditional schemas, oneOf/anyOf, $ref chains, draft-2020-12-specific features"
  - "State machine reachability proof: how to formally verify no orphan states or unintended cycles"
  - "Determinism engineering: identifying every source of non-determinism (clocks, env, seeds, models) and pinning them"

likely_gaps_for_mid:
  - "Coordination backend selection at scale: when FS locks fail; pg_advisory_xact_lock vs etcd compare-and-set tradeoffs"
  - "Multi-agent role isolation: enforcing allowed/forbidden actions at filesystem level via ACLs or service identities"
  - "Schema migration in flight: how to bump schema/v1 -> v2 while tasks are mid-flight; freeze + dual-validate strategy"
  - "Adversarial test design: writing red-team fixtures that exercise auth bypass, prompt injection, log tampering"
  - "Capacity math: signature_verify_p99 * cardinality + lock_acquire_p99 * concurrency = total latency budget"

must_learn_before_implementation:
  - "JSON Schema draft-2020-12 in depth (ajv toolchain or equivalent)"
  - "ed25519 sign/verify + sha256 hashing (libsodium or PyNaCl)"
  - "POSIX atomic file operations: open(O_CREAT|O_EXCL), rename, fsync, O_APPEND semantics"
  - "Append-only log + Merkle-style hash chain"
  - "FSM design: states, transitions, invariants, reachability"
  - "GitHub Actions (or equivalent) job authoring with required status checks"
  - "Prompt injection defense patterns (OWASP LLM01 reading helpful)"
  - "Replay-deterministic LLM invocation (seed + temperature + model pinning)"
```

---

# 7. LEARNING PATH

```yaml
learning_path:
  prerequisites:
    - "Python ≥ 3.11 or Node ≥ 20"
    - "Git fundamentals"
    - "Basic YAML reading/writing"
  module_1_schema_first_design:
    duration: 2-3 days
    topics:
      - "JSON Schema draft-2020-12 (json-schema.org tutorial + ajv quickstart)"
      - "Semver discipline for contracts"
    practice_task: "Author a 4-field schema with required/optional/enum/regex; validate 5 fixtures"
  module_2_filesystem_atomicity:
    duration: 1-2 days
    topics:
      - "POSIX rename/fsync atomicity (rationale + man pages)"
      - "O_EXCL gotchas on NFS"
      - "inotify or polling fallback"
    practice_task: "Implement a tiny file-based mutex with O_CREAT|O_EXCL; race 20 processes on it; observe winner count == 1"
  module_3_cryptographic_chain:
    duration: 2-3 days
    topics:
      - "sha256 + ed25519 (libsodium tutorial)"
      - "Hash-chain construction (prev_hash) and verification"
      - "Constant-time comparison; why timing matters"
    practice_task: "Write append-only JSONL with prev_hash; write a verifier that walks the chain; deliberately corrupt one line and confirm detection"
  module_4_state_machines:
    duration: 1-2 days
    topics:
      - "FSM in code: enum-driven transition tables"
      - "Reachability analysis"
    practice_task: "Implement an 11-state FSM with the parent plan's transitions; write tests asserting unreachable_states() == []"
  module_5_multi_agent_role_isolation:
    duration: 2-3 days
    topics:
      - "Allowed/forbidden actions per role"
      - "Inter-agent message via filesystem + ack files"
      - "Pipeline ordering vs parallel lanes"
    practice_task: "Build a 2-agent producer/consumer with ack file pattern; introduce a forbidden write and verify the consumer rejects"
  module_6_prompt_injection_defense:
    duration: 1-2 days
    topics:
      - "OWASP LLM Top 10: LLM01 Prompt Injection"
      - "Sentinel block wrapping; role isolation in prompts"
    practice_task: "Construct an injection payload in 'memory.content'; verify your sentinel-wrapped prompt does not leak system role"
  module_7_replay_determinism:
    duration: 1-2 days
    topics:
      - "Sources of non-determinism: clocks, RNG, env, model snapshots, signatures"
      - "Pinning strategy: seed + prompt_hash + model_version"
      - "Signature carve-out from artifact equality"
    practice_task: "Run a stub LLM call twice with same seed; assert byte-identical output; show what breaks when temperature > 0"
  module_8_ci_orchestration:
    duration: 1-2 days
    topics:
      - "GitHub Actions structure"
      - "Required status checks; structured log emission"
      - "AC-to-job 1:1 mapping discipline"
    practice_task: "Add 3 jobs to a sample repo: schema validation, banned-phrase lint, AC self-check; wire as required checks"
total_self_paced_estimate: 12-18 days
on_team_with_pairing: 6-9 days
```

---

# 8. RISK ANALYSIS

```yaml
implementation_risks:
  - id: RI-01
    risk: "Filesystem lock primitive misimplemented (missing fsync(dir), wrong O_EXCL flag) leads to silent double-claim"
    likelihood: medium
    impact: high
    mitigation: "T-410 lock contention harness (50 agents × 1000 trials) wired as a required CI check"
  - id: RI-02
    risk: "Hash chain verifier and writer disagree on canonical-JSON serialization rules (key ordering, whitespace)"
    likelihood: high
    impact: high
    mitigation: "Use a canonical-JSON library (RFC 8785 JCS); document field exclusion (entry_hash + signature) in code AND in §3.3"
  - id: RI-03
    risk: "Memory writer accidentally permits in-place edits via a single-file write path"
    likelihood: medium
    impact: high
    mitigation: "ci-memory-append-only walks every commit; reject any in-place memory file change"
  - id: RI-04
    risk: "Pipeline transport ack timeout misconfigured → blockers raised falsely"
    likelihood: medium
    impact: medium
    mitigation: "Timeout = lease_ttl_seconds * 0.5; document and enforce in §6.1; add e2e test for ack-loss scenario"

architectural_risks:
  - id: RA-01
    risk: "Filesystem-first design hits NFS or shared-storage edge cases when deployed to a shared volume"
    likelihood: medium
    impact: high
    mitigation: "Startup health check rejects NFS<v4 storage; coordinator backend mandatory at >20 agents"
  - id: RA-02
    risk: "Agent role split (archivist + memory_writer + catalog_builder) creates a 3-step pipeline that fails partially"
    likelihood: medium
    impact: medium
    mitigation: "Transactional staging + manifest file lists both steps; on failure archivist quarantines batch"
  - id: RA-03
    risk: "Signature verification cost grows superlinearly with skill/memory cardinality; catalog regen breaks SLO"
    likelihood: medium
    impact: medium
    mitigation: "bench-sig-verify CI job + pubkey cache + scale_thresholds backend switch"

performance_risks:
  - id: RP-01
    risk: "JSONL append throughput insufficient at >5000 writes/sec under coordinator lock"
    likelihood: low
    impact: medium
    mitigation: "Documented limit in §13 bottleneck_targets (single_writer: 5000, multi_writer: 800); recommend coordinator backend"
  - id: RP-02
    risk: "Catalog regen at 10k tasks exceeds hard_max 360s due to signature verify density"
    likelihood: medium
    impact: medium
    mitigation: "Hot-cache target 0.3s/1k signatures; incremental regen for unchanged subset"
  - id: RP-03
    risk: "Replay determinism breaks because env (libc version, OS clock granularity) varies across runs"
    likelihood: medium
    impact: medium
    mitigation: "skill.execution.reproducibility.env_snapshot_ref; document required env match; nightly replay job catches drift"

ambiguity_risks:
  - id: RA-AMB-01
    risk: "Canonical-JSON rules for entry_hash unspecified by JSON spec; implementations diverge"
    likelihood: high
    impact: high
    mitigation: "Adopt RFC 8785 JCS explicitly; reference in §3.3"
  - id: RA-AMB-02
    risk: "Coordinator backend switch threshold (20 agents) not enforced at runtime"
    likelihood: medium
    impact: medium
    mitigation: "Startup config check: agent_pool_size > 20 AND backend == filesystem → refuse start"
  - id: RA-AMB-03
    risk: "Skill prompt evolution: prompt.md edited but prompt_hash not updated"
    likelihood: high
    impact: medium
    mitigation: "Pre-commit hook computes sha256(prompt.md); rejects if mismatches skill.execution.prompt_hash; ci-schema-all catches at push"

systemic_risks:
  - id: RS-01
    risk: "Schema migration mid-flight: schema v1 → v2 while tasks still in PLANNING with v1 plans"
    likelihood: medium
    impact: high
    mitigation: "Freeze + dual-validate; tasks pin schema_version they were created under; ADR documents migration"
  - id: RS-02
    risk: "Key rotation breaks historical signature verification on archived state.jsonl entries"
    likelihood: medium
    impact: high
    mitigation: "Old pubkeys retained indefinitely in ops/keys/_archive/; verifier walks by signing-time pubkey"
  - id: RS-03
    risk: "Reviewer collusion via routing.yaml (same agent_id repeatedly assigned)"
    likelihood: low
    impact: medium
    mitigation: "self_approval_rule + reviewer rotation policy enforced by orchestrator"

risk_register_summary:
  total: 14
  by_likelihood:
    high: 3
    medium: 9
    low: 2
  by_impact:
    high: 7
    medium: 7
    low: 0
  highest_priority_to_address:
    - RI-02 (canonical-JSON ambiguity)
    - RA-AMB-01 (same; reinforces)
    - RA-AMB-03 (prompt_hash drift)
    - RI-01 (lock primitive bug)
    - RA-01 (NFS edge case)
```

---

# Critical Path Visualization

```
T-101 → T-102 → T-108 → T-109 → T-201 → T-202 → T-209 → T-301
 init    skill   task    state   FSM     chain   exec    e2e
                schema   trans                            harness
```

# Phase Gating

```yaml
phase_1_complete_when:
  - all_schemas_validated
  - tools/validate-all-schemas exits 0
  - CI green on empty fixtures
phase_2_complete_when:
  - FSM reaches all 11 states in tests
  - lock contention harness passes 1000 trials
  - memory_writer rejects in-place edits
  - all 6 agent runtimes pass smoke tests
phase_3_complete_when:
  - harness/e2e.sh exits 0
  - replay produces byte-identical artifacts
  - 3 bootstrap skills compose end-to-end
phase_4_complete_when:
  - all 14 acceptance_jobs green on main
  - all benchmark targets met
  - all adversarial fixtures behave per spec
release_v1.2:
  - all phase exits met
  - critic re-review verdict == APPROVED
  - changelog updated
  - VERSION bumped to 1.2.0
```
