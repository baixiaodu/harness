"""Dashboard route modules."""

from harness.dashboard.routes.approvals import router as approvals_router
from harness.dashboard.routes.events import router as events_router
from harness.dashboard.routes.projects_read import router as projects_read_router
from harness.dashboard.routes.projects_write import router as projects_write_router
from harness.dashboard.routes.runtimes import router as runtimes_router
from harness.dashboard.routes.workspace import router as workspace_router

__all__ = [
    "approvals_router",
    "events_router",
    "projects_read_router",
    "projects_write_router",
    "runtimes_router",
    "workspace_router",
]
