"""CatalogBuilderAgent stub (T-213). Regenerates 4 catalog index files using
catalog/.staging/ atomic temp+rename pattern. Publishes ops/.catalog-hash.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore

from src.agents.base import BaseAgent

CATALOG_INDEXES: tuple[str, ...] = (
    "skills.index.yaml",
    "artifacts.index.yaml",
    "memory.index.yaml",
    "decisions.index.yaml",
)


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _serialize(body: Dict[str, Any]) -> str:
    if yaml is not None:
        return yaml.safe_dump(body, sort_keys=True)
    return json.dumps(body, sort_keys=True, indent=2)


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp." + secrets.token_hex(4))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, content.encode("utf-8"))
        try:
            os.fdatasync(fd)
        except (AttributeError, OSError):
            os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))


class CatalogBuilderAgent(BaseAgent):
    role = "catalog_builder"

    def __init__(
        self,
        agent_id: str = "main",
        model_version: str = "claude-opus-4-7",
        catalog_root: Path = Path("catalog"),
        catalog_hash_path: Path = Path("ops/.catalog-hash"),
    ) -> None:
        super().__init__(agent_id=agent_id, role="catalog_builder", model_version=model_version)
        self.catalog_root = Path(catalog_root)
        self.catalog_hash_path = Path(catalog_hash_path)

    def _staging_dir(self) -> Path:
        d = self.catalog_root / ".staging"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _build_index(self, name: str, sources: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "index": name,
            "generated_at": _utc_now_iso(),
            "generated_by": f"agent:{self.role}.{self.agent_id}",
            "entries": list(sources),
        }

    def regenerate(
        self,
        skills: Optional[List[Dict[str, Any]]] = None,
        artifacts: Optional[List[Dict[str, Any]]] = None,
        memory: Optional[List[Dict[str, Any]]] = None,
        decisions: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        # Permission gate on the final write targets.
        self.require_permission(str(self.catalog_root) + "/", "write")
        self.require_permission(str(self.catalog_hash_path), "write")

        sources_map = {
            "skills.index.yaml": skills or [],
            "artifacts.index.yaml": artifacts or [],
            "memory.index.yaml": memory or [],
            "decisions.index.yaml": decisions or [],
        }
        staging = self._staging_dir()
        staged_paths: Dict[str, Path] = {}
        for name in CATALOG_INDEXES:
            body = self._build_index(name, sources_map[name])
            staged = staging / name
            _atomic_write(staged, _serialize(body))
            staged_paths[name] = staged

        final_paths: Dict[str, str] = {}
        for name, staged in staged_paths.items():
            final = self.catalog_root / name
            final.parent.mkdir(parents=True, exist_ok=True)
            os.replace(str(staged), str(final))
            final_paths[name] = str(final)

        h = hashlib.sha256()
        for name in CATALOG_INDEXES:
            final = Path(final_paths[name])
            h.update(name.encode("utf-8"))
            h.update(b"\x00")
            h.update(final.read_bytes())
            h.update(b"\x00")
        digest = "sha256:" + h.hexdigest()
        self.catalog_hash_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.catalog_hash_path, digest + "\n")
        return {"indexes": final_paths, "catalog_hash": digest}

    def run(self, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload = payload or {}
        return self.regenerate(
            skills=payload.get("skills"),
            artifacts=payload.get("artifacts"),
            memory=payload.get("memory"),
            decisions=payload.get("decisions"),
        )


__all__ = ["CatalogBuilderAgent", "CATALOG_INDEXES"]
