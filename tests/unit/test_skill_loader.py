"""Tests for src/skills/loader.py (T-218)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest
import yaml

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.crypto import keys as keys_mod  # noqa: E402
from src.crypto.sig import encode_sig, sign  # noqa: E402


def _canonical(d: dict) -> bytes:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


@pytest.fixture
def tmp_repo(tmp_path, monkeypatch):
    """Sandbox repo: real schema/ + isolated ops/keys/ + skills/."""
    real_schema = _ROOT / "schema"
    target_schema = tmp_path / "schema"
    target_schema.mkdir()
    for f in real_schema.iterdir():
        if f.is_file():
            (target_schema / f.name).write_bytes(f.read_bytes())
    monkeypatch.chdir(tmp_path)
    new_keys = Path("ops/keys")
    new_keys.mkdir(parents=True)
    monkeypatch.setattr(keys_mod, "KEYS_DIR", new_keys)
    (tmp_path / "skills").mkdir()
    return tmp_path


def _register(agent_id: str) -> None:
    try:
        keys_mod.register_agent(agent_id)
    except FileExistsError:
        pass


def _build_skill(
    tmp_repo: Path,
    skill_name: str = "AUTH_MODULE",
    version: str = "1.0.0",
    prompt_body: str = "# Role\nstub\n",
    signing_agent_id: str = "executor.signer",
    tamper_prompt: bool = False,
    omit_signature: bool = False,
) -> tuple:
    """Write a skill bundle at skills/<SKILL>/<VERSION>/. Returns (skill_dir, prompt_hash)."""
    skill_dir = tmp_repo / "skills" / skill_name / version
    skill_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = skill_dir / "prompt.md"
    prompt_path.write_text(prompt_body)
    prompt_hash = "sha256:" + hashlib.sha256(prompt_body.encode("utf-8")).hexdigest()

    skill = {
        "skill_id": skill_name,
        "version": version,
        "metadata": {
            "name": skill_name,
            "summary": "test skill",
            "owner": signing_agent_id,
            "status": "active",
            "tags": ["test"],
        },
        "interface": {
            "inputs": [
                {"name": "x", "type": "string", "required": True, "description": "stub"}
            ],
            "outputs": [
                {"name": "out", "type": "file", "description": "stub", "artifact": True}
            ],
        },
        "execution": {
            "modes": ["autonomous"],
            "prompt_ref": str(prompt_path),
            "prompt_hash": prompt_hash,
            "agent_role": "executor",
            "model_version": "claude-opus-4-7",
            "max_runtime_seconds": 600,
            "parallel_safe": False,
        },
        "validation": {
            "validators": [{"id": "V-1", "type": "schema", "target": "out"}],
            "thresholds": {"min_pass_rate": 1.0, "max_severity_allowed": "low"},
        },
        "lifecycle": {
            "state": "active",
            "history": [
                {"version": version, "change": "init", "at": "2026-05-11T00:00:00Z"}
            ],
        },
        "signed_by": signing_agent_id,
    }

    if not omit_signature:
        _register(signing_agent_id)
        priv, _pub = keys_mod.load_keypair(signing_agent_id)
        raw = sign(_canonical(skill), priv)
        skill["signature"] = encode_sig(raw)

    (skill_dir / "skill.yaml").write_text(yaml.safe_dump(skill, sort_keys=True))

    if tamper_prompt:
        prompt_path.write_text("# Role\nTAMPERED\n")

    return skill_dir, prompt_hash


def test_load_skill_happy_path(tmp_repo):
    _build_skill(tmp_repo)
    from src.skills.loader import load_skill

    s = load_skill("AUTH_MODULE@1.0.0")
    assert s["skill_id"] == "AUTH_MODULE"
    assert s["version"] == "1.0.0"
    assert s["signature"].startswith("ed25519:")


def test_load_skill_prompt_hash_mismatch_raises(tmp_repo):
    _build_skill(tmp_repo, tamper_prompt=True)
    from src.skills.loader import PromptHashMismatch, load_skill

    with pytest.raises(PromptHashMismatch):
        load_skill("AUTH_MODULE@1.0.0")


def test_load_skill_missing_signature_raises(tmp_repo):
    _build_skill(tmp_repo, omit_signature=True)
    from src.skills.loader import SignatureInvalid, load_skill

    with pytest.raises(SignatureInvalid):
        load_skill("AUTH_MODULE@1.0.0")


def test_load_skill_missing_skill_yaml_raises(tmp_repo):
    (tmp_repo / "skills" / "NOPE" / "1.0.0").mkdir(parents=True)
    from src.skills.loader import SkillLoadError, load_skill

    with pytest.raises(SkillLoadError):
        load_skill("NOPE@1.0.0")


def test_load_skill_bad_signature_raises(tmp_repo):
    skill_dir, _ = _build_skill(tmp_repo)
    sk_path = skill_dir / "skill.yaml"
    body = yaml.safe_load(sk_path.read_text())
    body["signature"] = "ed25519:AAAA" + body["signature"][len("ed25519:") + 4 :]
    sk_path.write_text(yaml.safe_dump(body, sort_keys=True))
    from src.skills.loader import SignatureInvalid, load_skill

    with pytest.raises(SignatureInvalid):
        load_skill("AUTH_MODULE@1.0.0")
