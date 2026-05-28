"""harness dashboard — CLI adapter for the Ralph web dashboard.

Usage:
    harness dashboard [project] [--port PORT] [--host HOST] [--no-open]

The FastAPI application and route handlers live in ``harness.dashboard``.
This file only handles argument parsing, workspace resolution, and
the uvicorn server lifecycle.
"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from harness.colors import error, info, warn
from harness.discovery import find_workspace


def _find_dashboard_workspace(explicit: str | None) -> Path | None:
    """Resolve a workspace for the dashboard.

    1. Explicit --workspace path (must be a directory)
    2. Auto-detect via find_workspace from cwd
    3. Walk up from cwd looking for a directory containing sub-workspaces
       (any child dir with .ralph/projects/)
    """
    if explicit:
        p = Path(explicit).resolve()
        return p if p.is_dir() else None

    cwd = Path.cwd().resolve()
    ws = find_workspace(cwd)
    if ws:
        return ws

    candidate = cwd
    while True:
        for child in candidate.iterdir():
            if child.is_dir() and not child.name.startswith("."):
                if (child / ".ralph" / "projects").is_dir():
                    return candidate
        parent = candidate.parent
        if parent == candidate:
            break
        candidate = parent
    return None


def register_dashboard(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("dashboard", help="Launch Ralph web dashboard")
    parser.add_argument("project", nargs="?", default="", help="Project name (optional)")
    parser.add_argument("--port", type=int, default=8080, help="Server port (default: 8080)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser")
    parser.add_argument("--workspace", type=str, default="", help="Workspace path (auto-detected if omitted)")
    parser.set_defaults(func=handle_dashboard)


def handle_dashboard(args: argparse.Namespace) -> int:
    try:
        from uvicorn import Config, Server
        import fastapi  # noqa: F401 — verify fastapi is available before create_app()
    except ImportError:
        print(error("Dashboard dependencies not installed."), file=sys.stderr)
        print(info("  pip install harness[dashboard]"), file=sys.stderr)
        print(info("  # or if using uv:"), file=sys.stderr)
        print(info("  uv pip install harness[dashboard]"), file=sys.stderr)
        return 1

    workspace = _find_dashboard_workspace(args.workspace or None)
    if not workspace:
        print(error("No harness workspace found. Run 'harness init' first."), file=sys.stderr)
        print(info("  Or specify a parent directory: harness dashboard --workspace <path>"), file=sys.stderr)
        return 1

    from harness.dashboard import create_app
    app = create_app(workspace)
    url = f"http://{args.host}:{args.port}"
    print(info(f"Starting Ralph Dashboard at {url}"))
    print(info(f"  Workspace: {workspace}"))
    if args.project:
        print(info(f"  Default project: {args.project}"))

    if not args.no_open:
        webbrowser.open(url)

    config = Config(app=app, host=args.host, port=args.port, log_level="warning")
    server = Server(config)
    try:
        server.run()
    except KeyboardInterrupt:
        print(warn("\nDashboard stopped."))
    return 0
