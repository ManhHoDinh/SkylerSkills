"""Verify the 3 bootstrap skills (PROJECT_SCAFFOLD, AUTH_MODULE, INTEGRATION_TEST)
are released, signed, and loadable via src.skills.loader.

Also verifies tools/release-skill is idempotent (re-running produces the same
prompt_hash) and the orchestration/routing.yaml validates against its schema."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.skills.loader import load_skill  # noqa: E402

BOOTSTRAP_REFS = [
    "PROJECT_SCAFFOLD@1.0.0",
    "AUTH_MODULE@1.0.0",
    "INTEGRATION_TEST@1.0.0",
]


@pytest.fixture(autouse=True)
def _chdir_repo(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)


@pytest.mark.parametrize("ref", BOOTSTRAP_REFS)
def test_bootstrap_skill_loads(ref):
    s = load_skill(ref)
    assert s["execution"]["agent_role"] == "executor"
    assert s["execution"]["prompt_hash"].startswith("sha256:")
    assert s["signature"].startswith("ed25519:")
    assert s["signed_by"] == "executor.signer"


def test_auth_module_depends_on_scaffold():
    s = load_skill("AUTH_MODULE@1.0.0")
    assert "PROJECT_SCAFFOLD@1.0.0" in s.get("dependencies", {}).get("skills", [])


def test_integration_test_depends_on_auth():
    s = load_skill("INTEGRATION_TEST@1.0.0")
    assert "AUTH_MODULE@1.0.0" in s.get("dependencies", {}).get("skills", [])


def test_routing_yaml_validates_against_schema():
    schema = json.loads((REPO_ROOT / "schema" / "routing.schema.json").read_text())
    data = yaml.safe_load((REPO_ROOT / "orchestration" / "routing.yaml").read_text())
    jsonschema.validate(data, schema)
    target_roles = {r["target"]["agent_role"] for r in data["routes"]}
    assert target_roles == {"executor"}
    skill_refs = {r["match"].get("skill_ref") for r in data["routes"] if "skill_ref" in r["match"]}
    assert skill_refs >= {
        "PROJECT_SCAFFOLD@1.0.0",
        "AUTH_MODULE@1.0.0",
        "INTEGRATION_TEST@1.0.0",
    }


def test_release_skill_is_idempotent(tmp_path):
    """Re-running release-skill on a bootstrap skill produces the same prompt_hash."""
    skill_path = REPO_ROOT / "skills" / "PROJECT_SCAFFOLD" / "1.0.0" / "skill.yaml"
    before = yaml.safe_load(skill_path.read_text())
    before_hash = before["execution"]["prompt_hash"]

    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "release-skill"),
         "PROJECT_SCAFFOLD", "1.0.0", "--signer", "executor.signer"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr

    after = yaml.safe_load(skill_path.read_text())
    assert after["execution"]["prompt_hash"] == before_hash
    assert after["signature"].startswith("ed25519:")
