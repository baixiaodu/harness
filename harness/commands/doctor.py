"""harness doctor — diagnose common issues."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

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
    parser.add_argument("--migrate", action="store_true", help="Migrate project .ralph/ to workspace/.ralph/projects/<name>/")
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


def _check_legacy_ralph_dirs(workspace: Path) -> list[Path]:
    """Scan projects/ for legacy project/.ralph/ directories."""
    legacy = []
    projects_dir = workspace / "projects"
    if not projects_dir.is_dir():
        return legacy
    for candidate in sorted(projects_dir.iterdir()):
        if candidate.is_dir() and (candidate / ".ralph").is_dir():
            legacy.append(candidate)
    return legacy


def _migrate_project_ralph(workspace: Path, project_dir: Path) -> bool:
    """Migrate project/.ralph/ runtime state to workspace/.ralph/projects/<name>/.

    Moves only real files (skips symlinks which point to shared templates).
    Removes project/.ralph/ after migration. Also cleans up .gitignore.
    """
    project_name = project_dir.name
    src_ralph = project_dir / ".ralph"
    dst_ralph = workspace / ".ralph" / "projects" / project_name

    if not src_ralph.is_dir():
        return False

    dst_ralph.mkdir(parents=True, exist_ok=True)

    # State files to migrate (real files only, not symlinks)
    STATE_FILES = [
        "prd.json", "session-state.json", "progress.txt",
        "recovery-config.json", "failure-snapshot.json",
        ".last-branch", ".pause", ".overseer-action",
        "overseer-status.json", "overseer.log",
    ]
    STATE_DIRS = ["logs", "archives", "phases", "context-history"]

    moved = 0
    for name in STATE_FILES:
        src = src_ralph / name
        if src.is_file() and not src.is_symlink():
            shutil.move(str(src), str(dst_ralph / name))
            moved += 1

    for name in STATE_DIRS:
        src = src_ralph / name
        if src.is_dir() and not src.is_symlink():
            shutil.move(str(src), str(dst_ralph / name))
            moved += 1

    # Move session-state.json from session-state subdirectory if it exists
    session_dir = src_ralph / "session-state.json"
    if session_dir.is_file() and not session_dir.is_symlink():
        if not (dst_ralph / "session-state.json").exists():
            shutil.move(str(session_dir), str(dst_ralph / "session-state.json"))
            moved += 1

    # Remove the old project/.ralph/ directory
    shutil.rmtree(src_ralph, ignore_errors=True)

    # Create symlinks in PROJECT_DIR for runtime state files
    SYMLINK_FILES = ["prd.json", "progress.txt", "session-state.json"]
    for name in SYMLINK_FILES:
        src = dst_ralph / name
        link = project_dir / name
        if src.exists() and not link.exists():
            link.symlink_to(src)
            moved += 1

    # Update project .gitignore: remove old .ralph/ entries, add symlink entries
    gitignore = project_dir / ".gitignore"
    if gitignore.is_file():
        lines = gitignore.read_text(encoding="utf-8").splitlines()
        # Remove old .ralph/ entries
        filtered = [l for l in lines if l.strip() not in (
            ".ralph/", ".ralph", ".ralph/*",
            ".ralph/prd.json", ".ralph/progress.txt", ".ralph/session-state.json",
            ".ralph/overseer-status.json", ".ralph/recovery-config.json",
            ".ralph/failure-snapshot.json",
        )]
        # Add symlink entries if not already present
        has_symlink_section = any("Ralph runtime state" in l for l in filtered)
        if not has_symlink_section:
            filtered.append("")
            filtered.append("# Ralph runtime state symlinks (point to workspace/.ralph/projects/<name>/)")
            for name in SYMLINK_FILES:
                if name not in filtered:
                    filtered.append(name)
        if len(filtered) != len(lines):
            gitignore.write_text("\n".join(filtered) + "\n", encoding="utf-8")

    print(ok(f"  Migrated {project_name}: {moved} items moved to {dst_ralph}"))
    return True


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

    # Handle --migrate
    if args.migrate:
        templates = find_templates_dir()
        if templates is None:
            print(error("Could not find workspace .ralph/ directory."), file=sys.stderr)
            return 1
        workspace = templates.parent
        legacy = _check_legacy_ralph_dirs(workspace)
        if not legacy:
            print(ok("No legacy project/.ralph/ directories found. Already migrated."))
            return 0
        print(bold(f"\nMigrating {len(legacy)} project(s)...\n"))
        for project_dir in legacy:
            _migrate_project_ralph(workspace, project_dir)
        print(ok("\nMigration complete."))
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

    # Legacy .ralph/ check
    templates = find_templates_dir()
    if templates:
        workspace = templates.parent
        legacy = _check_legacy_ralph_dirs(workspace)
        if legacy:
            print()
            print(warn(f"Legacy project/.ralph/ found in {len(legacy)} project(s):"))
            for p in legacy:
                print(f"  - {p.name}")
            print(info("  Run 'harness doctor --migrate' to consolidate to workspace/.ralph/projects/<name>/"))

    print()

    if not deps_ok or has_conflicts:
        if not deps_ok:
            print(warn("Some dependencies are missing. Install them and run 'harness doctor' again."))
        if has_conflicts:
            print(warn("Run 'harness doctor --skills' to auto-backup conflicting skills."))
        return 1

    print(ok("All checks passed. Harness is ready to go."))
    return 0
