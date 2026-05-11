"""Filesystem lock backend (wraps fs_lock module)."""
from __future__ import annotations

from typing import Union

from src.locks import fs_lock
from src.locks.backends import LockBackend
from src.locks.fs_lock import Lock, NotAcquired


class FilesystemLockBackend(LockBackend):
    name = "filesystem"

    def acquire(
        self,
        task_id: str,
        agent_id: str,
        lease_ttl_seconds: int,
        signing_agent_id: str,
    ) -> Union[Lock, NotAcquired]:
        return fs_lock.acquire(task_id, agent_id, lease_ttl_seconds, signing_agent_id)

    def renew(self, task_id: str, agent_id: str) -> bool:
        return fs_lock.renew(task_id, agent_id)

    def release(self, task_id: str, agent_id: str) -> bool:
        return fs_lock.release(task_id, agent_id)
