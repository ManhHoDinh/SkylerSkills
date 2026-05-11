"""ValidatorAgent stub (T-210). Schema + banned-phrase + file-exists + fake-completion checks."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import jsonschema

from src.agents.base import BaseAgent

SCHEMA_DIR = Path("schema")

# Heuristic banned phrases that signal hallucinated success or placeholders left in.
BANNED_PHRASES: tuple[str, ...] = (
    "TODO: implement",
    "lorem ipsum",
    "as an AI language model",
    "I cannot",
    "definitely works",
    "trust me",
    "FIXME later",
    "<<<placeholder>>>",
)

# Fake-completion signatures: artifacts that claim done while obviously empty or unchanged.
FAKE_COMPLETION_MARKERS: tuple[str, ...] = (
    "executor-placeholder-v1",
    "stub-not-implemented",
    "no-op-output",
)


def _utc_now_iso() -> str:
    return (
        _dt.datetime.now(_dt.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


class ValidatorAgent(BaseAgent):
    role = "validator"

    def __init__(self, agent_id: str = "validator.main", role: str = "validator", model_version: str = "claude-opus-4-7", **kw: Any):
        super().__init__(agent_id=agent_id, role=role, model_version=model_version, **kw)

    def run(
        self,
        target: Dict[str, Any],
        schema_ref: Optional[str] = None,
        artifact_paths: Optional[List[str]] = None,
        check_fake_completion: bool = True,
    ) -> Dict[str, Any]:
        """Run validators. Returns a result dict with .ok and per-check details."""
        checks: List[Dict[str, Any]] = []
        ok = True

        if schema_ref:
            res = self._check_schema(target, schema_ref)
            checks.append(res)
            ok = ok and res["ok"]

        if artifact_paths is not None:
            res = self._check_files_exist(artifact_paths)
            checks.append(res)
            ok = ok and res["ok"]

        res = self._check_banned_phrases(target, artifact_paths or [])
        checks.append(res)
        ok = ok and res["ok"]

        if check_fake_completion:
            res = self._check_fake_completion(artifact_paths or [])
            checks.append(res)
            ok = ok and res["ok"]

        return {
            "ok": ok,
            "checks": checks,
            "validator": f"agent:{self.role}.{self.agent_id}",
            "at": _utc_now_iso(),
        }

    # ---------- checks ----------

    def _check_schema(self, target: Dict[str, Any], schema_ref: str) -> Dict[str, Any]:
        path = Path(schema_ref) if "/" in schema_ref else SCHEMA_DIR / schema_ref
        try:
            schema = json.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            return {"id": "schema", "ok": False, "error": f"schema not found: {path}"}
        try:
            jsonschema.validate(target, schema)
            return {"id": "schema", "ok": True, "schema": str(path)}
        except jsonschema.ValidationError as e:
            return {"id": "schema", "ok": False, "error": str(e)[:500]}

    def _check_files_exist(self, paths: Iterable[str]) -> Dict[str, Any]:
        missing: List[str] = [p for p in paths if not Path(p).exists()]
        return {
            "id": "files_exist",
            "ok": len(missing) == 0,
            "missing": missing,
        }

    def _check_banned_phrases(self, target: Dict[str, Any], paths: Iterable[str]) -> Dict[str, Any]:
        hits: List[Dict[str, Any]] = []
        # scan target dict
        body = json.dumps(target, sort_keys=True, default=str)
        for phrase in BANNED_PHRASES:
            if phrase.lower() in body.lower():
                hits.append({"location": "target", "phrase": phrase})
        for p in paths:
            try:
                txt = Path(p).read_text("utf-8", errors="replace")
            except (FileNotFoundError, IsADirectoryError, PermissionError):
                continue
            low = txt.lower()
            for phrase in BANNED_PHRASES:
                if phrase.lower() in low:
                    hits.append({"location": p, "phrase": phrase})
        return {"id": "banned_phrases", "ok": len(hits) == 0, "hits": hits}

    def _check_fake_completion(self, paths: Iterable[str]) -> Dict[str, Any]:
        hits: List[Dict[str, Any]] = []
        for p in paths:
            try:
                txt = Path(p).read_text("utf-8", errors="replace")
            except (FileNotFoundError, IsADirectoryError, PermissionError):
                continue
            for marker in FAKE_COMPLETION_MARKERS:
                if marker in txt:
                    hits.append({"path": p, "marker": marker})
        return {"id": "fake_completion", "ok": len(hits) == 0, "hits": hits}


__all__ = ["ValidatorAgent", "BANNED_PHRASES", "FAKE_COMPLETION_MARKERS"]
