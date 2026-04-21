"""Harness CLI entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from harness.commands import (
    register_audit,
    register_bootstrap,
    register_doctor,
    register_implement,
    register_init,
    register_logs,
    register_new,
    register_plan,
    register_recover,
    register_run,
    register_status,
    register_sync,
)


def _get_version() -> str:
    """Read version from pyproject.toml to avoid hard-coded drift."""
    try:
        project_root = Path(__file__).parent.parent
        pyproject = project_root / "pyproject.toml"
        if pyproject.exists():
            for line in pyproject.read_text(encoding="utf-8").splitlines():
                if line.startswith("version"):
                    return line.split("=")[-1].strip().strip('"')
    except Exception:
        pass
    return "0.1.2"


VERSION = _get_version()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harness",
        description="Open Harness CLI — autonomous agent orchestration toolkit",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    register_init(subparsers)
    register_new(subparsers)
    register_plan(subparsers)
    register_run(subparsers)
    register_implement(subparsers)
    register_status(subparsers)
    register_logs(subparsers)
    register_audit(subparsers)
    register_sync(subparsers)
    register_bootstrap(subparsers)
    register_recover(subparsers)
    register_doctor(subparsers)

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

    return func(parsed)


if __name__ == "__main__":
    sys.exit(main())
