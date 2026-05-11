# PROJECT_SCAFFOLD@1.0.0

Bootstrap skill that generates a deterministic project scaffold for a chosen language and optional framework.

- Inputs: `project_name`, `language`, optional `framework`.
- Output: `scaffold.json` with sorted file list + sha256 hashes.
- Agent role: executor. Parallel-safe. Deterministic (seed=1, temperature=0).

Release with `tools/release-skill PROJECT_SCAFFOLD 1.0.0 --signer executor.signer`.
