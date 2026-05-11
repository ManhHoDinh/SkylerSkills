# AUTH_MODULE@1.0.0

Bootstrap skill that overlays a minimal authentication module on top of a project scaffold produced by `PROJECT_SCAFFOLD@1.0.0`.

- Inputs: `scaffold_ref` (artifact ref), `auth_strategy`, optional `session_ttl_seconds`.
- Output: `auth_module.json` with sorted file list + sha256 hashes.
- Agent role: executor. Parallel-safe. Deterministic.

Release with `tools/release-skill AUTH_MODULE 1.0.0 --signer executor.signer`.
