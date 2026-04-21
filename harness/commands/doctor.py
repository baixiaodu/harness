"""harness doctor — diagnose common issues."""

from __future__ import annotations

import argparse
import shutil
import sys

from harness.colors import bold, error, info, ok, warn
from harness.discovery import find_templates_dir
from harness.skill_manager import (
    backup_conflicting_skills,
    detect_conflicts,
    format_conflict_report,
    restore_skills,
)


def register_doctor(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("doctor", help="Diagnose common issues")
    parser.add_argument("--skills", action="store_true", help="Check skill conflicts only")
    parser.add_argument("--restore-skills", action="store_true", help="Restore backed-up user skills")
    parser.set_defaults(func=handle_doctor)


def _check_dependencies() -> tuple[list[tuple[str, str]], bool]:
    checks = {
        "claude": "Claude CLI",
        "jq": "jq (JSON processor)",
        "tmux": "tmux (terminal multiplexer)",
        "node": "Node.js",
        "docker": "Docker",
    }

    results = []
    all_ok = True

    for cmd, label in checks.items():
        found = shutil.which(cmd) is not None
        results.append((label, ok("found") if found else error("missing")))
        if not found:
            all_ok = False

    templates = find_templates_dir()
    if templates:
        results.append((".ralph/ templates", ok(f"{templates}")))
    else:
        results.append((".ralph/ templates", error("not found")))
        all_ok = False

    return results, all_ok


def _check_skill_conflicts(workspace_root: Path | None = None) -> tuple[str, bool]:
    """Check for skill conflicts. Returns (report_text, has_conflicts)."""
    if workspace_root is None:
        from pathlib import Path
        workspace_root = Path.cwd()

    report = detect_conflicts(workspace_root)
    if report.conflicts:
        text = format_conflict_report(report)
        return text, True
    return "No skill conflicts detected.", False


def handle_doctor(args: argparse.Namespace) -> int:
    # Handle --restore-skills first
    if args.restore_skills:
        restored = restore_skills()
        if restored:
            print(ok(f"Restored {len(restored)} skill(s):"))
            for p in restored:
                print(f"  - {p}")
        else:
            print(info("No skills to restore."))
        return 0

    # Handle --skills only
    if args.skills:
        print(bold("\nSkill Conflict Check\n"))
        report_text, has_conflicts = _check_skill_conflicts()
        print(report_text)
        if has_conflicts:
            print(warn("\nRun 'harness doctor --skills' from your workspace to auto-backup."))
            return 1
        print(ok("\nAll skill checks passed."))
        return 0

    # Full doctor check
    results, deps_ok = _check_dependencies()

    print(bold("\nHarness Doctor\n"))
    for label, status in results:
        print(f"  {label:<25} {status}")

    # Skill conflicts
    print()
    skill_report, has_conflicts = _check_skill_conflicts()
    if has_conflicts:
        print(warn("Skill conflicts detected:"))
        print(skill_report)
    else:
        print(ok("Skills                    no conflicts"))

    print()

    if not deps_ok or has_conflicts:
        if not deps_ok:
            print(warn("Some dependencies are missing. Install them and run 'harness doctor' again."))
        if has_conflicts:
            print(warn("Run 'harness doctor --skills' to auto-backup conflicting skills."))
        return 1

    print(ok("All checks passed. Harness is ready to go."))
    return 0
