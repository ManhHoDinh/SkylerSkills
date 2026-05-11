# INTEGRATION_TEST@1.0.0

Bootstrap skill that authors deterministic integration tests for an existing scaffold + auth module.

- Inputs: `scaffold_ref`, `auth_ref`, optional `coverage_target` (decimal string, default `'0.8'`).
- Output: `integration_test.json` with sorted test list + sha256 hashes.
- Agent role: executor. Parallel-safe. Deterministic.

Release with `tools/release-skill INTEGRATION_TEST 1.0.0 --signer executor.signer`.
