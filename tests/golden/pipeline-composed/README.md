# Composed pipeline golden output

This directory captures the **deterministic** output of `harness/e2e.sh` when
driven with seed=42 and frozen_time=2026-05-11T00:00:00Z.

The harness composes a single-step plan that stands in for the eventual
`PROJECT_SCAFFOLD@1.0.0 → AUTH_MODULE@1.0.0 → INTEGRATION_TEST@1.0.0` chain
(skills authored by Worker A in `skills/`).  When those skills are wired in,
the harness should drive each step in sequence and the manifest should
expand to cover their per-step artifacts.

## Layout

- `manifest.yaml` — expected paths, schema bindings, state-chain transitions.
- `generate.py`   — regenerate the manifest after intentional harness changes.

## Properties asserted by the regression tests

`tests/integration/test_e2e_pipeline.py` checks:

1. `harness/e2e.sh` exits 0.
2. Every path in `manifest.expected_paths` exists in the work directory.
3. `tools/verify-chain` exits 0 on the produced `state/tasks.state.jsonl`.
4. The state chain matches `manifest.state_chain` event-for-event.
5. `ops/.catalog-hash` equals `sha256("<name>\0<bytes>\0" × 4 indices)`.

`tests/integration/test_replay_determinism.py` checks:

6. A pinned-keys replay produces a byte-identical signature-stripped hash
   set (the contract `tools/replay-bench` enforces).
7. Tampering with any non-signature byte is detected.
