"""Parallel-step scheduler (T-306). Groups parallel_safe steps respecting deps."""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Dict, Iterable, List, Sequence


class CycleError(Exception):
    """Raised when dependency_graph contains a cycle."""


class ParallelScheduler:
    """Schedule plan steps into batches that can run concurrently."""

    def __init__(self, max_concurrent_per_task: int = 4):
        self.max_concurrent_per_task = int(max_concurrent_per_task)

    def schedule(
        self,
        plan_steps: Sequence[Dict[str, Any]],
        dependency_graph: Dict[str, Any] | None = None,
        max_concurrent_per_task: int | None = None,
    ) -> List[List[Dict[str, Any]]]:
        """Return list of batches; each batch is a list of step dicts that may run in parallel.

        Rules:
          - A step appears in a batch only after all its `depends_on` ids have appeared in
            an earlier batch.
          - Within a batch every step has parallel_safe == True.
          - A step with parallel_safe != True is placed alone in its own batch.
          - Each parallel batch is further chunked to obey max_concurrent_per_task.
        """
        cap = int(max_concurrent_per_task or self.max_concurrent_per_task)
        if cap < 1:
            cap = 1

        by_id: Dict[str, Dict[str, Any]] = {s["step_id"]: s for s in plan_steps}
        in_deg: Dict[str, int] = {sid: 0 for sid in by_id}
        adj: Dict[str, List[str]] = defaultdict(list)

        # Build adjacency from each step's own depends_on (authoritative).
        for sid, step in by_id.items():
            for dep in step.get("depends_on") or []:
                if dep not in by_id:
                    continue
                adj[dep].append(sid)
                in_deg[sid] += 1

        # Additionally honor dependency_graph edges of type ordering/data (ignore "resource"
        # for parallelization purposes — those just imply lock contention, not order).
        if dependency_graph:
            for edge in dependency_graph.get("edges") or []:
                etype = edge.get("type")
                if etype == "resource":
                    continue
                a = edge.get("from")
                b = edge.get("to")
                if a in by_id and b in by_id:
                    if b not in adj[a]:
                        adj[a].append(b)
                        in_deg[b] += 1

        ready = deque(sorted(sid for sid, d in in_deg.items() if d == 0))
        batches: List[List[Dict[str, Any]]] = []
        emitted = 0

        while ready:
            current_layer: List[str] = []
            while ready:
                current_layer.append(ready.popleft())

            parallel_steps: List[Dict[str, Any]] = []
            solo_steps: List[Dict[str, Any]] = []
            for sid in current_layer:
                step = by_id[sid]
                if step.get("parallel_safe"):
                    parallel_steps.append(step)
                else:
                    solo_steps.append(step)

            for i in range(0, len(parallel_steps), cap):
                chunk = parallel_steps[i : i + cap]
                batches.append(chunk)
                emitted += len(chunk)
            for step in solo_steps:
                batches.append([step])
                emitted += 1

            for sid in current_layer:
                for nxt in adj.get(sid, ()):
                    in_deg[nxt] -= 1
                    if in_deg[nxt] == 0:
                        ready.append(nxt)
            ready = deque(sorted(ready))

        if emitted != len(by_id):
            raise CycleError(
                f"cycle detected in plan_steps: emitted {emitted} of {len(by_id)}"
            )
        return batches


__all__ = ["ParallelScheduler", "CycleError"]
