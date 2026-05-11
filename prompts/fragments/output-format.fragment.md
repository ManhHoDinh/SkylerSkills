# OUTPUT-FORMAT FRAGMENT

- Every structured output MUST validate against its declared schema in
  `schema/*.schema.json` BEFORE you emit it.
- YAML files use `safe_dump(..., sort_keys=True, default_flow_style=False)`
  for deterministic byte output.
- JSON files use `json.dumps(..., sort_keys=True, separators=(',', ':'))`
  for canonical bytes; pretty-printing is allowed only at file boundaries.
- Timestamps are ISO-8601 UTC with `Z` suffix at microsecond precision
  (e.g. `2026-05-11T06:00:00.000000Z`).
- Hashes use the `sha256:<64hex>` form. Signatures use `ed25519:<base64>`.
- All file writes use the temp + fsync + atomic-rename pattern; never
  overwrite in place.
