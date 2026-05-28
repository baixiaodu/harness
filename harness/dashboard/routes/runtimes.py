"""Runtime management API routes."""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from harness.dashboard.runtime_store import RuntimeStore

router = APIRouter(prefix="/api/runtimes", tags=["runtimes"])

# Shared store instance — injected via app.state in create_app.
_store: RuntimeStore | None = None
_sweeper_thread: threading.Thread | None = None
_sweeper_stop = threading.Event()


def get_store() -> RuntimeStore:
    if _store is None:
        raise HTTPException(status_code=503, detail="Runtime store not initialized")
    return _store


def init_store(store: RuntimeStore) -> None:
    global _store
    _store = store


def start_sweeper(store: RuntimeStore, interval: float = 30.0, threshold: float = 150.0) -> None:
    """Start a background thread that marks stale runtimes offline."""
    global _sweeper_thread, _sweeper_stop
    if _sweeper_thread and _sweeper_thread.is_alive():
        return

    _sweeper_stop.clear()

    def loop() -> None:
        while not _sweeper_stop.is_set():
            _sweeper_stop.wait(timeout=interval)
            if _sweeper_stop.is_set():
                break
            stale = store.sweep_stale(threshold)
            if stale:
                print(f"[runtime-sweeper] marked offline: {stale}")

    _sweeper_thread = threading.Thread(target=loop, name="runtime-sweeper", daemon=True)
    _sweeper_thread.start()


def stop_sweeper() -> None:
    _sweeper_stop.set()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/register")
def register_runtime(body: dict[str, Any], store: RuntimeStore = Depends(get_store)) -> dict[str, Any]:
    rt = store.register(
        workspace_id=body.get("workspace_id", ""),
        daemon_id=body.get("daemon_id", ""),
        name=body.get("name", "Unnamed Runtime"),
        runtime_mode=body.get("runtime_mode", "local"),
        provider=body.get("provider", ""),
        device_info=body.get("device_info") or {},
        metadata=body.get("metadata") or {},
    )
    return {
        "id": rt.id,
        "workspace_id": rt.workspace_id,
        "daemon_id": rt.daemon_id,
        "name": rt.name,
        "runtime_mode": rt.runtime_mode,
        "provider": rt.provider,
        "status": rt.status,
        "device_info": rt.device_info,
        "metadata": rt.metadata,
        "last_seen_at": rt.last_seen_at,
        "created_at": rt.created_at,
        "updated_at": rt.updated_at,
    }


@router.post("/{runtime_id}/heartbeat")
def heartbeat_runtime(runtime_id: str, store: RuntimeStore = Depends(get_store)) -> dict[str, Any]:
    rt = store.heartbeat(runtime_id)
    if not rt:
        raise HTTPException(status_code=404, detail="Runtime not found")
    return {"id": rt.id, "status": rt.status, "last_seen_at": rt.last_seen_at}


@router.get("")
def list_runtimes(workspace_id: str | None = None, store: RuntimeStore = Depends(get_store)) -> list[dict[str, Any]]:
    runtimes = store.list_all(workspace_id=workspace_id or None)
    return [
        {
            "id": rt.id,
            "workspace_id": rt.workspace_id,
            "daemon_id": rt.daemon_id,
            "name": rt.name,
            "runtime_mode": rt.runtime_mode,
            "provider": rt.provider,
            "status": rt.status,
            "device_info": rt.device_info,
            "metadata": rt.metadata,
            "last_seen_at": rt.last_seen_at,
            "created_at": rt.created_at,
            "updated_at": rt.updated_at,
        }
        for rt in runtimes
    ]


@router.get("/{runtime_id}")
def get_runtime(runtime_id: str, store: RuntimeStore = Depends(get_store)) -> dict[str, Any]:
    rt = store.get(runtime_id)
    if not rt:
        raise HTTPException(status_code=404, detail="Runtime not found")
    return {
        "id": rt.id,
        "workspace_id": rt.workspace_id,
        "daemon_id": rt.daemon_id,
        "name": rt.name,
        "runtime_mode": rt.runtime_mode,
        "provider": rt.provider,
        "status": rt.status,
        "device_info": rt.device_info,
        "metadata": rt.metadata,
        "last_seen_at": rt.last_seen_at,
        "created_at": rt.created_at,
        "updated_at": rt.updated_at,
    }


@router.delete("/{runtime_id}")
def deregister_runtime(runtime_id: str, store: RuntimeStore = Depends(get_store)) -> dict[str, Any]:
    ok = store.deregister(runtime_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Runtime not found")
    return {"id": runtime_id, "status": "deregistered"}
