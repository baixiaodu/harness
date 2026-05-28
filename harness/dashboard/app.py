"""FastAPI application factory for the Ralph Dashboard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.discovery import find_templates_dir


def create_app(workspace: Path) -> Any:
    """Create and return a FastAPI application."""
    try:
        from fastapi import FastAPI
        from fastapi.middleware.cors import CORSMiddleware
    except ImportError as e:
        raise RuntimeError(
            "Dashboard dependencies not installed. Run: pip install harness[dashboard]"
        ) from e

    from harness.dashboard.deps import Workspace
    from harness.dashboard.routes import (
        approvals_router,
        events_router,
        projects_read_router,
        projects_write_router,
        runtimes_router,
        workspace_router,
    )
    from harness.dashboard.routes.auth import router as auth_router
    from harness.dashboard.routes.runtimes import init_store, start_sweeper
    from harness.dashboard.routes.spa import register_spa_routes
    from harness.dashboard.runtime_store import RuntimeStore

    app = FastAPI(title="Ralph Dashboard", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Inject workspace into app.state so dependencies can access it
    templates_dir = find_templates_dir(workspace)
    app.state.workspace = Workspace(path=workspace, templates_dir=templates_dir)

    # Runtime store + sweeper
    runtime_store = RuntimeStore(persist_path=workspace / ".ralph" / "runtimes.json")
    init_store(runtime_store)
    start_sweeper(runtime_store)

    # Mount API routers
    app.include_router(auth_router)
    app.include_router(projects_read_router)
    app.include_router(projects_write_router)
    app.include_router(approvals_router)
    app.include_router(events_router)
    app.include_router(workspace_router)
    app.include_router(runtimes_router)

    # Static SPA — prefer workspace copy, fallback to package built-in
    # Registered LAST so /{path:path} doesn't intercept API routes
    static_dir = workspace / "dashboard"
    if not (static_dir / "index.html").is_file():
        static_dir = Path(__file__).parent.parent / "data" / "dashboard" / "dist"
    register_spa_routes(app, static_dir)

    return app
