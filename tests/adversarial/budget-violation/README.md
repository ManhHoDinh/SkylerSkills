# Budget-violation adversarial fixtures

Each subdirectory contains a `plan.yaml` + `task.yaml` pair that violates
exactly one of the three time-bound invariants enforced by
`tools/verify-time-bounds` (AC-014):

| Fixture              | Invariant violated   | Detector message id |
|----------------------|----------------------|---------------------|
| `lease-too-short/`   | TB-LEASE-MIN         | lease_ttl_seconds < 60 |
| `runtime-too-long/`  | TB-RUNTIME-LEASE     | max_runtime_seconds > lease_ttl_seconds - 30 |
| `wall-too-short/`    | TB-WALL-STEPS        | max_wall_minutes*60 < sum(steps[*].estimated_minutes)*60 |

Expected behavior: `tools/verify-time-bounds <fixture>/plan.yaml` exits
non-zero and emits the listed violation `id` in its JSON record.

Companion test:
`tests/integration/test_phase4_adversarial.py::test_budget_violation_plans_fail`.
