"""harness audit — show tool audit log."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from harness.colors import error, print_table, warn, ok
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir


def register_audit(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("audit", help="Show tool audit log")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("-n", type=int, default=10, dest="count", help="Number of entries (default: 10)")
    parser.add_argument("--blocked-only", action="store_true", help="Only show blocked operations")
    parser.set_defaults(func=handle_audit)


def handle_audit(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    audit_path = templates / "tool-audit.jsonl"
    if not audit_path.exists():
        print(error("No tool-audit.jsonl found."), file=sys.stderr)
        return 1

    try:
        lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
    except Exception as e:
        print(error(f"Failed to read audit log: {e}"), file=sys.stderr)
        return 1

    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    if args.blocked_only:
        entries = [e for e in entries if e.get("blocked")]

    entries = entries[-args.count:]

    if not entries:
        print("No audit entries found.")
        return 0

    rows = []
    for e in entries:
        blocked = e.get("blocked", False)
        status = warn("BLOCKED") if blocked else ok("OK")
        rows.append([
            e.get("tool", "N/A"),
            e.get("operation", "N/A")[:40],
            status,
            e.get("timestamp", "N/A")[:19],
        ])

    print_table("Tool Audit Log", ["Tool", "Operation", "Status", "Timestamp"], rows)
    return 0
