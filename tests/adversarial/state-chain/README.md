# state-chain adversarial fixture

`tampered_line.jsonl` contains a single state-transition line whose
`prev_hash` is not the canonical genesis hash (`"0" * 64`). This is the
simplest possible chain-integrity violation: any well-formed JSONL
state-transition log MUST begin with a line whose `prev_hash` equals
the genesis hash.

Expected behavior: `tools/verify-chain tampered_line.jsonl` exits
non-zero (specifically exit code 4 — genesis prev_hash mismatch).

Companion test:
`tests/integration/test_phase4_adversarial.py::test_state_chain_tampered_detected`.
