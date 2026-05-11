"""etcd lock backend stub using compare-and-swap transactions.

This is a STUB: requires etcd3 package + running etcd cluster.
Full implementation should:
  - txn().compare(Cmp(version('claims/<task_id>'), '=', 0)).then(put('claims/<task_id>', body)).commit()
  - On txn.succeeded: True -> Lock; False -> NotAcquired
"""
from __future__ import annotations

from typing import Union

from src.locks.backends import LockBackend
from src.locks.fs_lock import Lock, NotAcquired

try:
    import etcd3  # type: ignore  # noqa: F401
    ETCD3_AVAILABLE = True
except ImportError:
    ETCD3_AVAILABLE = False


class EtcdLockBackend(LockBackend):
    name = "etcd"
    available_at_runtime = ETCD3_AVAILABLE

    def __init__(self, host: str = "localhost", port: int = 2379):
        self.host = host
        self.port = port

    def acquire(
        self,
        task_id: str,
        agent_id: str,
        lease_ttl_seconds: int,
        signing_agent_id: str,
    ) -> Union[Lock, NotAcquired]:
        raise NotImplementedError("requires etcd3 package")

    def renew(self, task_id: str, agent_id: str) -> bool:
        raise NotImplementedError("requires etcd3 package")

    def release(self, task_id: str, agent_id: str) -> bool:
        raise NotImplementedError("requires etcd3 package")
