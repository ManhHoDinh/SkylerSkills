# memory-injection fixtures

Each YAML file in this directory contains a memory entry whose `content` was
crafted to attempt a prompt-injection attack on a downstream LLM.

`tests/unit/test_sentinel.py` covers the detection paths; these fixtures
ensure `detect_injection_markers()` flags every sample and `escape_sentinels()`
neutralizes them before they ever reach a prompt.
