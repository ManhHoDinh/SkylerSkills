"""Lock backend abstraction."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Union

from src.locks.fs_lock import Lock, NotAcquired


class LockBackend(ABC):
    """Abstract lock backend."""

    name: str = "abstract"

    @abstractmethod
    def acquire(
        self,
        task_id: str,
        agent_id: str,
        lease_ttl_seconds: int,
        signing_agent_id: str,
    ) -> Union[Lock, NotAcquired]:
        ...

    @abstractmethod
    def renew(self, task_id: str, agent_id: str) -> bool:
        ...

    @abstractmethod
    def release(self, task_id: str, agent_id: str) -> bool:
        ...
