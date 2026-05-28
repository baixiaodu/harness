"""Static SPA route registration."""

from __future__ import annotations

from pathlib import Path


def register_spa_routes(app, static_dir: Path) -> None:
    """Register static SPA serving routes on the FastAPI app.

    Called by create_app() after all API routers are mounted so that
    the catch-all /{path:path} route doesn't intercept API requests.
    """
    if not (static_dir / "index.html").is_file():
        return

    from fastapi.responses import FileResponse

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/{path:path}")
    def spa_fallback(path: str) -> FileResponse:
        f = static_dir / path
        if f.is_file():
            return FileResponse(f)
        return FileResponse(static_dir / "index.html")
