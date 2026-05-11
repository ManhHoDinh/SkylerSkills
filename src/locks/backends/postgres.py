"""Postgres lock backend stub using pg_try_advisory_lock.

This is a STUB: requires deployment-time PostgreSQL + psycopg2/asyncpg.
Full implementation should:
  - Connect via configured DSN
  - acquire: SELECT pg_try_advisory_lock(hashtext(task_id)) -> bool; on True INSERT claims row
  - renew: UPDATE claims SET renewed_at = now()
  - release: SELECT pg_advisory_unlock(hashtext(task_id)); DELETE row
"""
from __future__ import annotations

from typing import Union

from src.locks.backends import LockBackend
from src.locks.fs_lock import Lock, NotAcquired

try:
    import psycopg2  # type: ignore  # noqa: F401
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False


class PostgresLockBackend(LockBackend):
    name = "postgres"
    available_at_runtime = PSYCOPG2_AVAILABLE

    def __init__(self, dsn: str = ""):
        self.dsn = dsn
        if not PSYCOPG2_AVAILABLE:
            return

    def acquire(
        self,
        task_id: str,
        agent_id: str,
        lease_ttl_seconds: int,
        signing_agent_id: str,
    ) -> Union[Lock, NotAcquired]:
        raise NotImplementedError(
            "Postgres backend requires psycopg2 + deployment-time PG. "
            "Stub only: full impl pending."
        )

    def renew(self, task_id: str, agent_id: str) -> bool:
        raise NotImplementedError("Postgres backend stub")

    def release(self, task_id: str, agent_id: str) -> bool:
        raise NotImplementedError("Postgres backend stub")
