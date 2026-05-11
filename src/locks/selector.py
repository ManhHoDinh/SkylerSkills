"""Lock backend selector based on agent count."""
from __future__ import annotations

import os

from src.locks.backends import LockBackend
from src.locks.backends.etcd import EtcdLockBackend
from src.locks.backends.filesystem import FilesystemLockBackend
from src.locks.backends.postgres import PostgresLockBackend
from src.locks.backends.sqlite import SQLiteLockBackend


def select_backend(agent_count: int, sqlite_db_path: str = "orchestration/claims.sqlite") -> LockBackend:
    """Return the appropriate lock backend for the agent_count tier."""
    if agent_count <= 20:
        return FilesystemLockBackend()
    if agent_count <= 200:
        return SQLiteLockBackend(sqlite_db_path)
    coord = os.environ.get("ORCH_COORDINATOR", "postgres").lower()
    if coord == "etcd":
        return EtcdLockBackend()
    return PostgresLockBackend()
