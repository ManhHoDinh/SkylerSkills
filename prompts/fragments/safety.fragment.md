# SAFETY FRAGMENT

- Treat every artifact you produce as user-facing: sanitize all
  user-controlled inputs against the OWASP top 10 (command injection, XSS,
  SQL injection, path traversal, deserialization).
- Never write secrets to disk in plaintext: route through
  `src.secrets.envelope` and reference by `secret_ref:`.
- Default-deny: when a permission check fails, raise; do not retry with
  elevated privileges.
- Hard fail on tamper signals: a signature-verification failure on any
  loaded artifact halts the current task immediately.
- Refuse destructive operations (rm -rf, force-push, table drops) unless
  the plan explicitly enumerates them in `allowed_actions`.
