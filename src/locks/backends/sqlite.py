"""SQLite lock backend using stdlib sqlite3 with WAL."""
from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

import jsonschema

from src.crypto import keys as crypto_keys
from src.crypto import sig as crypto_sig
from src.locks.backends import LockBackend
from src.locks.fs_lock import Lock, NotAcquired, SCHEMA_PATH


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical_json(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sign_body(body: dict, signing_agent_id: str) -> str:
    priv, _ = crypto_keys.load_keypair(signing_agent_id)
    unsigned = {k: v for k, v in body.items() if k != "signature"}
    sig_bytes = crypto_sig.sign(_canonical_json(unsigned), priv)
    return crypto_sig.encode_sig(sig_bytes)


def _load_schema() -> dict:
    return json.loads(Path(SCHEMA_PATH).read_text())


class SQLiteLockBackend(LockBackend):
    name = "sqlite"

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS claims (
                    task_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    claimed_at TEXT NOT NULL,
                    lease_ttl_seconds INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    signature TEXT NOT NULL
                )
                """
            )
        finally:
            conn.close()

    def acquire(
        self,
        task_id: str,
        agent_id: str,
        lease_ttl_seconds: int,
        signing_agent_id: str,
    ) -> Union[Lock, NotAcquired]:
        body = {
            "task_id": task_id,
            "agent_id": agent_id,
            "claimed_at": _now_iso(),
            "renewed_at": None,
            "lease_ttl_seconds": lease_ttl_seconds,
            "lock_nonce": secrets.token_hex(16),
        }
        body["signature"] = _sign_body(body, signing_agent_id)
        jsonschema.validate(body, _load_schema())
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "INSERT OR IGNORE INTO claims (task_id, agent_id, claimed_at, lease_ttl_seconds, body, signature) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    agent_id,
                    body["claimed_at"],
                    lease_ttl_seconds,
                    json.dumps(body, sort_keys=True),
                    body["signature"],
                ),
            )
            if cur.rowcount == 1:
                conn.execute("COMMIT")
                return Lock(path=Path(f"sqlite://{self.db_path}#{task_id}"), body=body)
            conn.execute("COMMIT")
            return NotAcquired(f"lock already held for {task_id}")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def renew(self, task_id: str, agent_id: str) -> bool:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT body, agent_id FROM claims WHERE task_id = ?", (task_id,)
            ).fetchone()
            if row is None or row[1] != agent_id:
                return False
            body = json.loads(row[0])
            body["renewed_at"] = _now_iso()
            conn.execute(
                "UPDATE claims SET body = ? WHERE task_id = ? AND agent_id = ?",
                (json.dumps(body, sort_keys=True), task_id, agent_id),
            )
            return True
        finally:
            conn.close()

    def release(self, task_id: str, agent_id: str) -> bool:
        conn = self._connect()
        try:
            cur = conn.execute(
                "DELETE FROM claims WHERE task_id = ? AND agent_id = ?",
                (task_id, agent_id),
            )
            return cur.rowcount > 0
        finally:
            conn.close()
