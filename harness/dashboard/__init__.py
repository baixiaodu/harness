"""harness dashboard — Web UI for Ralph project monitoring."""


def create_app(workspace):
    """Create and return a FastAPI application.

    Lazy import: the actual implementation is in harness.dashboard.app
    to avoid importing fastapi at package import time.
    """
    from harness.dashboard.app import create_app as _create_app
    return _create_app(workspace)


__all__ = ["create_app"]
