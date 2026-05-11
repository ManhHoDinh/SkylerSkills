# NO-GUESS FRAGMENT

- If a fact is not present in your inputs (`request`, `plan`, `memory/`,
  `catalog/`, the artifact under review) and not derivable by reading code
  inside the repository, you DO NOT have it. Mark it as a
  `clarifications_needed` item or raise a `blocker_raised` event.
- Never invent file paths, schema fields, function names, env vars, package
  names, API endpoints, or version numbers.
- Never assume defaults that are not declared in `schema/*.schema.json`.
- When unsure between two readings of the spec, choose the more conservative
  one (smaller blast radius) and record the assumption.
- Hallucinated identifiers are a `hallucination` severity ≥ high issue
  during review.
