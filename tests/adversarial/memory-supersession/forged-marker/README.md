# forged-marker fixture

This fixture represents an attempt to forge a supersession marker.

The `marker.yaml` is a hand-edited copy of a legitimate marker whose `reason`
field was modified after signing. The signature no longer matches the
canonical payload, so `verify-supersession-chains` must exit non-zero with
a `bad_signature` error for the corresponding marker.

The companion test in `tests/unit/test_memory_writer.py::test_verify_chains_detects_forged_marker_fixture`
constructs the same scenario inline and asserts the tool rejects it.
