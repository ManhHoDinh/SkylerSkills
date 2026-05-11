"""Filesystem-backed agent keypair management."""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Tuple

from .sig import generate_keypair

KEYS_DIR = Path("ops/keys")


def _keys_dir() -> Path:
    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    return KEYS_DIR


def _priv_path(agent_id: str) -> Path:
    return _keys_dir() / f"{agent_id}.priv"


def _pub_path(agent_id: str) -> Path:
    return _keys_dir() / f"{agent_id}.pub"


def register_agent(agent_id: str) -> Tuple[bytes, bytes]:
    """Generate keypair for agent_id and persist to ops/keys/."""
    priv = _priv_path(agent_id)
    pub = _pub_path(agent_id)
    if priv.exists() or pub.exists():
        raise FileExistsError(f"keys already exist for agent {agent_id}")
    private_bytes, public_bytes = generate_keypair()
    pub.write_bytes(public_bytes)
    # write priv with mode 600
    fd = os.open(str(priv), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, private_bytes)
    finally:
        os.close(fd)
    os.chmod(str(priv), 0o600)
    return private_bytes, public_bytes


def load_keypair(agent_id: str) -> Tuple[bytes, bytes]:
    """Return (private_bytes, public_bytes) for agent_id."""
    priv = _priv_path(agent_id)
    pub = _pub_path(agent_id)
    if not priv.exists() or not pub.exists():
        raise FileNotFoundError(f"keys not found for agent {agent_id}")
    return priv.read_bytes(), pub.read_bytes()


def load_public_key(agent_id: str) -> bytes:
    """Return public key bytes for agent_id (no private key access)."""
    pub = _pub_path(agent_id)
    if not pub.exists():
        raise FileNotFoundError(f"public key not found for agent {agent_id}")
    return pub.read_bytes()


def list_known_agents() -> List[str]:
    """Return sorted list of agent_ids with a .pub file."""
    d = _keys_dir()
    return sorted(p.stem for p in d.iterdir() if p.suffix == ".pub" and p.is_file())
