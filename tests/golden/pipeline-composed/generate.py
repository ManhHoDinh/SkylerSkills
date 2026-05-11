#!/usr/bin/env python3
"""Regenerate tests/golden/pipeline-composed/manifest.yaml.

Run after any intentional harness/e2e.sh or skill change that alters the
artifact set or its signature-stripped content.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent.parent


def _load_replay_bench():
    """Load tools/replay-bench (no .py suffix) as a module."""
    spec = importlib.util.spec_from_loader(
        "_replay_bench",
        importlib.machinery.SourceFileLoader(
            "_replay_bench", str(_ROOT / "tools" / "replay-bench")
        ),
    )
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    rb = _load_replay_bench()
    work = Path(tempfile.mkdtemp(prefix="golden-pipeline-"))
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", str(_ROOT))
    res = subprocess.run(
        [
            str(_ROOT / "harness" / "e2e.sh"),
            "--work-dir", str(work),
            "--keep-work-dir",
        ],
        capture_output=True, text=True, env=env,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        return 1

    manifest_path = _HERE / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text("utf-8"))
    hashes = rb._hash_tree(work)
    manifest["expected_paths"] = sorted(hashes.keys())
    manifest["sha256_signature_stripped"] = {
        path: hashes[path] for path in sorted(hashes)
    }
    manifest_path.write_text(
        yaml.safe_dump(manifest, sort_keys=True, default_flow_style=False),
        encoding="utf-8",
    )
    print(f"updated {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
