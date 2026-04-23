"""harness new — create a new project in the workspace."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.discovery import find_workspace


def register_new(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("new", help="Create a new project in the workspace")
    parser.add_argument("name", help="Project name")
    parser.add_argument("--template", default="nestjs-vue", help="Project template (default: nestjs-vue)")
    parser.set_defaults(func=handle_new)


def handle_new(args: argparse.Namespace) -> int:
    workspace = find_workspace()
    if workspace is None:
        print(error("Not inside a harness workspace. Run 'harness init' first."), file=sys.stderr)
        return 1

    projects_dir = workspace / "projects"
    projects_dir.mkdir(exist_ok=True)

    project_path = projects_dir / args.name
    if project_path.exists():
        print(error(f"Project '{args.name}' already exists at {project_path}"), file=sys.stderr)
        return 1

    template_path = workspace / "templates" / args.template
    if not template_path.is_dir():
        print(error(f"Template '{args.template}' not found at {template_path}"), file=sys.stderr)
        print(info(f"Available templates: {', '.join(p.name for p in (workspace / 'templates').iterdir() if p.is_dir()) or 'none'}"), file=sys.stderr)
        return 1

    print(info(f"Creating project '{args.name}' from template '{args.template}'"))

    # Copy template
    shutil.copytree(template_path, project_path)

    # 1. Ensure IDENTITY.md exists
    identity_path = project_path / "IDENTITY.md"
    if not identity_path.exists():
        identity_path.write_text(
            f"# {args.name} — Identity\n\n"
            "## Tech Stack\n"
            "- Backend: (detect from package.json)\n"
            "- Frontend: (detect from package.json)\n\n"
            "## Directory Structure\n"
            "- backend/ — API server\n"
            "- frontend/ — Web client\n",
            encoding="utf-8",
        )
        print(info(f"Created {identity_path}"))

    # 2. Create project MEMORY.md
    memory_path = project_path / "MEMORY.md"
    if not memory_path.exists():
        memory_path.write_text(
            f"# {args.name} — Memory\n\n"
            "Learned decisions, lessons, and triage history for this project.\n\n",
            encoding="utf-8",
        )

    # 3. Create tasks/ directories
    for subdir in ("_backlog", "_in-progress", "_done"):
        (project_path / "tasks" / subdir).mkdir(parents=True, exist_ok=True)
    print(info("Created tasks/ directories"))

    # 4. Sync .ralph/ from workspace root
    workspace_ralph = workspace / ".ralph"
    project_ralph = project_path / ".ralph"
    if workspace_ralph.is_dir():
        project_ralph.mkdir(parents=True, exist_ok=True)
        # Copy core files
        core_files = [
            "ralph.sh", "ralph-phases.sh", "ralph-state.sh", "ralph-recovery.sh",
            "ralph-overseer.sh", "ralph-resume.sh", "ralph-guardian.sh",
            "ralph-loop-handlers.sh", "ralph-runner.sh", "ralph-watchdog.sh",
            "CLAUDE.md", "AGENTS.md", "prompt.md", "prd.json.example", "constraints.yaml",
        ]
        for fname in core_files:
            src = workspace_ralph / fname
            dst = project_ralph / fname
            if src.exists() and not dst.exists():
                shutil.copy2(src, dst)
        # Copy lib/
        lib_src = workspace_ralph / "lib"
        lib_dst = project_ralph / "lib"
        if lib_src.is_dir():
            lib_dst.mkdir(parents=True, exist_ok=True)
            for f in lib_src.iterdir():
                if f.is_file() and not (lib_dst / f.name).exists():
                    shutil.copy2(f, lib_dst / f.name)
        # Copy prompts/
        prompts_src = workspace_ralph / "prompts"
        prompts_dst = project_ralph / "prompts"
        if prompts_src.is_dir():
            prompts_dst.mkdir(parents=True, exist_ok=True)
            for f in prompts_src.iterdir():
                if f.is_file() and not (prompts_dst / f.name).exists():
                    shutil.copy2(f, prompts_dst / f.name)
        # Make scripts executable
        for f in project_ralph.glob("*.sh"):
            f.chmod(f.stat().st_mode | 0o111)
        print(info("Synced .ralph/ from workspace"))

    # 5. Link phases/ directory
    shared_phases = workspace / "projects" / ".ralph" / "phases"
    shared_phases.mkdir(parents=True, exist_ok=True)
    project_phases_link = project_ralph / "phases"
    if not project_phases_link.exists():
        try:
            project_phases_link.symlink_to(shared_phases.resolve())
            print(info("Linked phases/ directory"))
        except OSError:
            pass

    # 6. Initialize git if not present
    git_dir = project_path / ".git"
    if not git_dir.exists():
        result = subprocess.run(
            ["git", "init"],
            cwd=project_path,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            print(info("Initialized git repository"))
        else:
            print(warn(f"git init failed: {result.stderr.strip()}"))

    print(ok(f"Project '{args.name}' created at {project_path}"))
    print()
    print("Next steps:")
    print(f"  cd {project_path}")
    print(f"  harness run {args.name} 10    # Run Ralph loop")
    print()

    return 0
