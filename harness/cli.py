"""Harness CLI entry point."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from harness.commands import (
    register_audit,
    register_bootstrap,
    register_config,
    register_context,
    register_daemon,
    register_dashboard,
    register_doctor,
    register_implement,
    register_import,
    register_init,
    register_lifecycle,
    register_logs,
    register_new,
    register_plan,
    register_recover,
    register_run,
    register_status,
    register_sync,
    register_sync_skills,
    register_wiki,
)
from harness.logger import get_logger


def _get_version() -> str:
    """Read version from installed package metadata (preferred) or pyproject.toml (dev)."""
    try:
        from importlib.metadata import version
        return version("harness")
    except Exception:
        pass
    try:
        project_root = Path(__file__).parent.parent
        pyproject = project_root / "pyproject.toml"
        if pyproject.exists():
            for line in pyproject.read_text(encoding="utf-8").splitlines():
                if line.startswith("version"):
                    return line.split("=")[-1].strip().strip('"')
    except Exception:
        pass
    return "0.0.0"


VERSION = _get_version()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harness",
        description="Open Harness CLI — autonomous agent orchestration toolkit",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    register_init(subparsers)
    register_import(subparsers)
    register_new(subparsers)
    register_plan(subparsers)
    register_run(subparsers)
    register_implement(subparsers)
    register_status(subparsers)
    register_logs(subparsers)
    register_audit(subparsers)
    register_sync(subparsers)
    register_sync_skills(subparsers)
    register_bootstrap(subparsers)
    register_recover(subparsers)
    register_doctor(subparsers)
    register_context(subparsers)
    register_wiki(subparsers)
    register_dashboard(subparsers)
    register_config(subparsers)
    register_lifecycle(subparsers)
    register_daemon(subparsers)

    return parser


def main(args: list[str] | None = None) -> int:
    parser = build_parser()
    parsed = parser.parse_args(args)

    if not parsed.command:
        parser.print_help()
        return 0

    func = getattr(parsed, "func", None)
    if func is None:
        parser.print_help()
        return 0

    logger = get_logger()
    start = time.time()
    logger.info(
        "cli",
        "command_start",
        {
            "command": parsed.command,
            "args": vars(parsed),
            "cwd": str(Path.cwd()),
        },
    )

    try:
        result = func(parsed)
    except Exception as e:
        import traceback

        logger.error(
            "cli",
            "command_error",
            {
                "command": parsed.command,
                "error": str(e),
                "traceback": traceback.format_exc(),
            },
        )
        raise

    duration_ms = int((time.time() - start) * 1000)
    logger.info(
        "cli",
        "command_end",
        {
            "command": parsed.command,
            "exit_code": result if isinstance(result, int) else 0,
            "duration_ms": duration_ms,
        },
    )
    return result if isinstance(result, int) else 0


if __name__ == "__main__":
    sys.exit(main())
