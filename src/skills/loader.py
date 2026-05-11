"""Skill loader (T-218). Validates skill.yaml + verifies prompt_hash + ed25519 sig."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import jsonschema
import yaml

from src.crypto.keys import load_public_key
from src.crypto.sig import decode_sig, verify

SKILL_SCHEMA_PATH = Path("schema/skill.schema.json")
SKILLS_ROOT = Path("skills")

_SIG_EXCLUDE = {"signature"}


class SkillLoadError(Exception):
    """Generic skill load failure."""


class PromptHashMismatch(SkillLoadError):
    """sha256(prompt) != skill.execution.prompt_hash."""


class SignatureInvalid(SkillLoadError):
    """ed25519 signature verification failed."""


class SchemaInvalid(SkillLoadError):
    """skill.yaml does not validate against schema/skill.schema.json."""


def _canonical_json(d: Dict[str, Any]) -> bytes:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _strip(d: Dict[str, Any], exclude: set) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if k not in exclude}


def _parse_ref(skill_ref: str) -> Tuple[str, str]:
    if "@" not in skill_ref:
        raise SkillLoadError(f"skill_ref missing version: {skill_ref}")
    skill_id, version = skill_ref.split("@", 1)
    return skill_id, version


def _skill_dir(skill_id: str, version: str, root: Optional[Path] = None) -> Path:
    base = root if root is not None else SKILLS_ROOT
    return base / skill_id / version


def load_skill(
    skill_ref: str,
    root: Optional[Path] = None,
    schema_path: Optional[Path] = None,
    signing_agent_id_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Load + validate a skill.

    Steps:
      1. Read skill.yaml under skills/<SKILL_ID>/<version>/skill.yaml (or alt root).
      2. Validate against schema/skill.schema.json.
      3. Read execution.prompt_ref file, sha256-hash it, compare to prompt_hash.
      4. Verify ed25519 signature attached to skill.yaml.

    Returns the loaded skill dict (without stripping signature).
    """
    skill_id, version = _parse_ref(skill_ref)
    sdir = _skill_dir(skill_id, version, root)
    skill_yaml = sdir / "skill.yaml"
    if not skill_yaml.exists():
        raise SkillLoadError(f"skill.yaml not found: {skill_yaml}")
    skill = yaml.safe_load(skill_yaml.read_text("utf-8"))
    if not isinstance(skill, dict):
        raise SkillLoadError(f"skill.yaml did not parse to a dict: {skill_yaml}")

    schema_path = schema_path or SKILL_SCHEMA_PATH
    try:
        schema = json.loads(schema_path.read_text("utf-8"))
        jsonschema.validate(skill, schema)
    except jsonschema.ValidationError as e:
        raise SchemaInvalid(str(e)[:500]) from e

    # ---------- prompt hash ----------
    exec_block = skill.get("execution") or {}
    prompt_ref = exec_block.get("prompt_ref")
    declared = exec_block.get("prompt_hash") or ""
    if not prompt_ref or not declared.startswith("sha256:"):
        raise SkillLoadError("execution.prompt_ref or prompt_hash missing/malformed")
    prompt_path = Path(prompt_ref)
    if not prompt_path.is_absolute():
        # Resolve relative to the repo root; first try as-is, then under skill dir.
        if not prompt_path.exists():
            alt = sdir / prompt_ref
            if alt.exists():
                prompt_path = alt
    if not prompt_path.exists():
        raise SkillLoadError(f"prompt_ref not found: {prompt_ref}")
    body = prompt_path.read_bytes()
    got = "sha256:" + hashlib.sha256(body).hexdigest()
    if got != declared:
        raise PromptHashMismatch(
            f"prompt_hash mismatch: declared={declared} got={got} ref={prompt_path}"
        )

    # ---------- signature verification ----------
    sig_field = skill.get("signature")
    if not sig_field:
        raise SignatureInvalid("skill.yaml missing 'signature' field")
    signing_agent_id = signing_agent_id_override or skill.get("signed_by") or skill.get("metadata", {}).get("owner") or ""
    # Strip leading 'agent:role.' if owner stored that way.
    if signing_agent_id.startswith("agent:"):
        signing_agent_id = signing_agent_id[len("agent:") :]
    if "." in signing_agent_id and not _looks_like_keyfile(signing_agent_id):
        # If signing_agent_id is "role.name" we keep it as-is (matches ops/keys/<role.name>.pub).
        pass
    try:
        pub = load_public_key(signing_agent_id)
    except FileNotFoundError as e:
        raise SignatureInvalid(f"public key not found for {signing_agent_id}") from e
    try:
        raw_sig = decode_sig(sig_field)
    except ValueError as e:
        raise SignatureInvalid(str(e)) from e
    payload = _canonical_json(_strip(skill, _SIG_EXCLUDE))
    if not verify(payload, raw_sig, pub):
        raise SignatureInvalid("ed25519 signature did not verify against signed_by public key")

    return skill


def _looks_like_keyfile(s: str) -> bool:
    return s.endswith(".pub") or s.endswith(".priv")


__all__ = [
    "load_skill",
    "SkillLoadError",
    "PromptHashMismatch",
    "SignatureInvalid",
    "SchemaInvalid",
]
