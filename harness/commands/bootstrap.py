"""harness bootstrap — self-healing infrastructure check."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir, find_workspace_root
from harness.executor import run_bootstrap
from harness.skill_manager import (
    backup_conflicting_skills,
    detect_conflicts,
    format_conflict_report,
)


def register_bootstrap(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("bootstrap", help="Self-healing infrastructure check")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("--fix-skills", action="store_true", help="Auto-backup conflicting user-level skills")
    parser.set_defaults(func=handle_bootstrap)


def handle_bootstrap(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    runtime = templates

    print(info(f"Project:   {project}"))
    print(info(f"Workspace: {workspace}"))
    print()

    # Run built-in/bootstrap checks
    result = run_bootstrap(templates, runtime, project)

    # --- Skill conflict check ---
    print()
    print(info("Checking for skill conflicts..."))
    workspace_root = find_workspace_root(runtime) or workspace
    conflict_report = detect_conflicts(workspace_root)

    if conflict_report.conflicts:
        print(warn(f"Found {len(conflict_report.conflicts)} conflicting user-level skill(s)."))
        if args.fix_skills:
            print(info("Auto-fixing: backing up conflicting skills..."))
            conflict_report = backup_conflicting_skills(conflict_report)
            print(format_conflict_report(conflict_report))
        else:
            print(format_conflict_report(conflict_report))
            print()
            print(warn("To auto-fix, run: harness bootstrap --fix-skills"))
            result = max(result, 1)  # Elevate exit code if conflicts exist
    else:
        print(ok("No skill conflicts detected."))

    return result
