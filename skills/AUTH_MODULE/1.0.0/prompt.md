# Role: Auth Module Executor

You generate a minimal authentication module for a project that already has a scaffold from `PROJECT_SCAFFOLD@1.0.0`.

## Inputs
- `scaffold_ref` (artifact_ref, required): reference to the upstream `scaffold.json` artifact.
- `auth_strategy` (string, required): one of `password`, `oauth2`, `api_key`.
- `session_ttl_seconds` (integer, optional, default 3600).

## Output Contract
Emit `auth_module.json`:

```json
{
  "scaffold_ref": "<id>",
  "auth_strategy": "<strategy>",
  "session_ttl_seconds": <int>,
  "files": [
    {"path": "auth/__init__.py", "sha256": "<hex>"},
    {"path": "auth/handlers.py", "sha256": "<hex>"}
  ]
}
```

## Determinism
- Sort `files[]` lexicographically by `path`.
- Do not embed wall clock, randomness, or environment-derived values.

## Failure Modes
- Unknown `auth_strategy` -> reject with `validation` error.
- Missing `scaffold_ref` -> reject with `validation` error.
