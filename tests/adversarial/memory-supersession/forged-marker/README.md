# forged-marker fixture

This fixture represents an attempt to forge a supersession marker.

Files:
- `old_entry.yaml` — original memory entry, `entry_id=ADR-001`, status `superseded`.
- `new_entry.yaml` — replacement memory entry, `entry_id=ADR-002`, status `active`, `supersedes_id=ADR-001`.
- `forged_marker.yaml` — marker file whose `reason` field was modified
  after signing. The signature is a placeholder of zero bytes and does not
  match the canonical payload.
- `marker.yaml` — alternate copy of the forged marker (legacy filename).

Expected behavior: `tools/verify-supersession-chains` MUST exit non-zero
with a `bad_signature` error for `SM-2026-0001` when this fixture is
materialised into a sandbox memory tree.

The companion test
`tests/integration/test_phase4_adversarial.py::test_forged_marker_rejected`
runs the tool against this fixture and asserts the failure.
