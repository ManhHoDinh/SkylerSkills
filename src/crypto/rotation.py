"""Key rotation with timestamped archive lookup (T-303)."""
from __future__ import annotations

import datetime as _dt
import os
import shutil
from pathlib import Path
from typing import Optional, Tuple

from .keys import (
    KEYS_DIR,
    _priv_path,
    _pub_path,
    load_public_key,
    register_agent,
)
from .sig import generate_keypair, verify


ARCHIVE_DIR = KEYS_DIR / "_archive"


def _utc_now_date() -> str:
    return _dt.datetime.utcnow().strftime("%Y-%m-%dT%H-%M-%SZ")


def rotate_keypair(agent_id: str) -> Tuple[bytes, bytes]:
    """Archive current keys then generate+install new ones. Returns new (priv, pub)."""
    priv = _priv_path(agent_id)
    pub = _pub_path(agent_id)
    if not priv.exists() or not pub.exists():
        raise FileNotFoundError(f"cannot rotate: keys not found for {agent_id}")

    stamp = _utc_now_date()
    dest_dir = ARCHIVE_DIR / stamp
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(priv), str(dest_dir / f"{agent_id}.priv"))
    shutil.move(str(pub), str(dest_dir / f"{agent_id}.pub"))
    # set archived priv to 600
    try:
        os.chmod(str(dest_dir / f"{agent_id}.priv"), 0o600)
    except OSError:
        pass

    return register_agent(agent_id)


def _parse_stamp(name: str) -> Optional[_dt.datetime]:
    """Parse a YYYY-MM-DDTHH-MM-SSZ dir name back to UTC datetime."""
    try:
        return _dt.datetime.strptime(name, "%Y-%m-%dT%H-%M-%SZ").replace(
            tzinfo=_dt.timezone.utc
        )
    except ValueError:
        return None


def _parse_iso(ts: str) -> _dt.datetime:
    """Parse an ISO 8601 timestamp (with Z or offset) to UTC datetime."""
    s = ts.replace("Z", "+00:00")
    dt = _dt.datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return dt.astimezone(_dt.timezone.utc)


def verify_with_archive(
    msg: bytes, sig_bytes: bytes, agent_id: str, signing_time: Optional[str] = None
) -> bool:
    """Verify sig against any historic pub key valid at signing_time, then current.

    Strategy: try current pub key first (most common case). Then walk archive
    directories in reverse-chronological order, optionally skipping entries
    archived BEFORE signing_time (those keys were retired before the message
    was signed and cannot be valid).
    """
    # 1. current key
    try:
        cur_pub = load_public_key(agent_id)
        if verify(msg, sig_bytes, cur_pub):
            return True
    except FileNotFoundError:
        pass

    # 2. archive walk
    if not ARCHIVE_DIR.exists():
        return False
    signing_dt: Optional[_dt.datetime] = None
    if signing_time:
        try:
            signing_dt = _parse_iso(signing_time)
        except ValueError:
            signing_dt = None

    stamped = []
    for entry in ARCHIVE_DIR.iterdir():
        if not entry.is_dir():
            continue
        stamp_dt = _parse_stamp(entry.name)
        if stamp_dt is None:
            continue
        stamped.append((stamp_dt, entry))
    # most recent first
    stamped.sort(key=lambda x: x[0], reverse=True)

    for stamp_dt, entry in stamped:
        pub_file = entry / f"{agent_id}.pub"
        if not pub_file.exists():
            continue
        # archive timestamp is when the key was retired.
        # A signature is valid under this key only if it was signed
        # BEFORE the key was archived (i.e., signing_dt <= stamp_dt).
        if signing_dt is not None and signing_dt > stamp_dt:
            continue
        try:
            pub = pub_file.read_bytes()
        except OSError:
            continue
        if verify(msg, sig_bytes, pub):
            return True

    return False
