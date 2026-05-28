"""Platform FastAPI application factory."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from harness_platform.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle."""
    from harness_platform.services.heartbeat import start_heartbeat_monitor, stop_heartbeat_monitor

    # Startup
    await start_heartbeat_monitor()
    yield
    # Shutdown
    await stop_heartbeat_monitor()


def create_app() -> FastAPI:
    """Create and configure the platform FastAPI application."""
    app = FastAPI(
        title="Harness Platform",
        description="Agent + Human Collaboration Platform",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routers
    from harness_platform.routes import (
        activities,
        agents,
        auth,
        issues,
        knowledge,
        projects,
        runtimes,
        team,
        workspaces,
    )

    app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
    app.include_router(workspaces.router, prefix="/api/workspaces", tags=["workspaces"])
    app.include_router(projects.router, prefix="/api/workspaces", tags=["projects"])
    app.include_router(issues.router, prefix="/api/workspaces", tags=["issues"])
    app.include_router(agents.router, prefix="/api/workspaces", tags=["agents"])
    app.include_router(knowledge.router, prefix="/api/workspaces", tags=["knowledge"])
    app.include_router(activities.router, prefix="/api/workspaces", tags=["activities"])
    app.include_router(team.router, prefix="/api/workspaces", tags=["team"])
    app.include_router(runtimes.router, prefix="/api/runtimes", tags=["runtimes"])

    # Register WebSocket handlers
    from harness_platform.websocket import agent_ws, workspace_ws

    app.include_router(workspace_ws.router)
    app.include_router(agent_ws.router)

    return app


app = create_app()
