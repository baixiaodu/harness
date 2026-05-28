"""In-memory runtime store with JSON persistence."""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Runtime:
    id: str
    workspace_id: str
    daemon_id: str
    name: str
    runtime_mode: str  # "local" | "cloud"
    provider: str
    status: str  # "online" | "offline"
    device_info: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    last_seen_at: float = 0.0
    created_at: float = 0.0
    updated_at: float = 0.0


class RuntimeStore:
    """Thread-safe in-memory store for runtimes with JSON persistence."""

    def __init__(self, persist_path: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._runtimes: dict[str, Runtime] = {}
        self._persist_path = persist_path
        if persist_path and persist_path.exists():
            self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self._persist_path.read_text(encoding="utf-8"))
            for item in data.get("runtimes", []):
                rt = Runtime(**item)
                self._runtimes[rt.id] = rt
        except Exception:
            pass

    def _save(self) -> None:
        if not self._persist_path:
            return
        try:
            self._persist_path.parent.mkdir(parents=True, exist_ok=True)
            data = {"runtimes": [asdict(rt) for rt in self._runtimes.values()]}
            self._persist_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        except Exception:
            pass

    def register(
        self,
        workspace_id: str,
        daemon_id: str,
        name: str,
        runtime_mode: str,
        provider: str,
        device_info: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Runtime:
        with self._lock:
            now = time.time()
            # If a runtime with same daemon_id exists in this workspace, reuse it.
            for rt in self._runtimes.values():
                if rt.daemon_id == daemon_id and rt.workspace_id == workspace_id:
                    rt.name = name
                    rt.runtime_mode = runtime_mode
                    rt.provider = provider
                    rt.status = "online"
                    rt.device_info = device_info or {}
                    rt.metadata = metadata or {}
                    rt.last_seen_at = now
                    rt.updated_at = now
                    self._save()
                    return rt

            rt = Runtime(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                daemon_id=daemon_id,
                name=name,
                runtime_mode=runtime_mode,
                provider=provider,
                status="online",
                device_info=device_info or {},
                metadata=metadata or {},
                last_seen_at=now,
                created_at=now,
                updated_at=now,
            )
            self._runtimes[rt.id] = rt
            self._save()
            return rt

    def heartbeat(self, runtime_id: str) -> Runtime | None:
        with self._lock:
            rt = self._runtimes.get(runtime_id)
            if not rt:
                return None
            rt.status = "online"
            rt.last_seen_at = time.time()
            rt.updated_at = time.time()
            self._save()
            return rt

    def get(self, runtime_id: str) -> Runtime | None:
        with self._lock:
            return self._runtimes.get(runtime_id)

    def list_all(self, workspace_id: str | None = None) -> list[Runtime]:
        with self._lock:
            results = list(self._runtimes.values())
            if workspace_id:
                results = [rt for rt in results if rt.workspace_id == workspace_id]
            return results

    def deregister(self, runtime_id: str) -> bool:
        with self._lock:
            if runtime_id in self._runtimes:
                del self._runtimes[runtime_id]
                self._save()
                return True
            return False

    def mark_offline(self, runtime_id: str) -> bool:
        with self._lock:
            rt = self._runtimes.get(runtime_id)
            if rt and rt.status == "online":
                rt.status = "offline"
                rt.updated_at = time.time()
                self._save()
                return True
            return False

    def sweep_stale(self, threshold_seconds: float = 150.0) -> list[str]:
        """Mark runtimes offline if no heartbeat for threshold_seconds."""
        with self._lock:
            now = time.time()
            stale_ids = [
                rt_id
                for rt_id, rt in self._runtimes.items()
                if rt.status == "online" and now - rt.last_seen_at > threshold_seconds
            ]
            for rt_id in stale_ids:
                self._runtimes[rt_id].status = "offline"
                self._runtimes[rt_id].updated_at = now
            if stale_ids:
                self._save()
            return stale_ids
