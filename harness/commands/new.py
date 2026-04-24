"""harness new — create a new project in the workspace."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.discovery import find_workspace


def register_new(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("new", help="Create a new project in the workspace")
    parser.add_argument("name", help="Project name")
    parser.add_argument("--template", default=None, help="Include full template (backend+frontend). Omit for scaffold-only.")
    parser.set_defaults(func=handle_new)


def _symlink_file(src: Path, dst: Path) -> None:
    """Create a symlink from dst to src, replacing dst if it exists."""
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    dst.symlink_to(src.resolve())


def _symlink_dir(src: Path, dst: Path) -> None:
    """Create a directory symlink from dst to src, replacing dst if it exists."""
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    dst.symlink_to(src.resolve(), target_is_directory=True)


def _sync_ralph_symlinks(workspace_ralph: Path, project_ralph: Path) -> list[str]:
    """Symlink shared .ralph/ content from workspace; create runtime-only dirs locally."""
    project_ralph.mkdir(parents=True, exist_ok=True)
    synced: list[str] = []

    # Files / dirs that are shared (symlinked)
    for item in workspace_ralph.iterdir():
        name = item.name
        dst = project_ralph / name

        # Skip macOS metadata and runtime-only dirs
        if name == ".DS_Store":
            continue

        if item.is_dir():
            if name == "logs":
                # Runtime-only: create real directory
                dst.mkdir(parents=True, exist_ok=True)
                continue
            # Symlink shared directories (lib, prompts)
            _symlink_dir(item, dst)
            synced.append(f"{name}/ → symlink")
        else:
            # Symlink shared files (scripts, docs, configs)
            _symlink_file(item, dst)
            synced.append(f"{name} → symlink")

    return synced


def handle_new(args: argparse.Namespace) -> int:
    workspace = find_workspace()
    if workspace is None:
        # Diagnose why find_workspace() failed
        cwd = Path.cwd()
        diag = []
        if not (cwd / ".ralph").is_dir():
            diag.append("missing .ralph/ directory")
        elif not (cwd / ".ralph" / "ralph-state.sh").is_file():
            diag.append(".ralph/ exists but missing ralph-state.sh")
        if not (cwd / "IDENTITY.md").is_file():
            diag.append("missing IDENTITY.md")
        detail = f" ({'; '.join(diag)})" if diag else ""
        print(error(f"Not inside a harness workspace{detail}. Run 'harness init' first."), file=sys.stderr)
        return 1

    projects_dir = workspace / "projects"
    projects_dir.mkdir(exist_ok=True)

    project_path = projects_dir / args.name
    if project_path.exists():
        print(error(f"Project '{args.name}' already exists at {project_path}"), file=sys.stderr)
        return 1

    import shutil

    if args.template:
        # Full template mode: copy everything including backend/frontend
        template_path = workspace / "templates" / args.template
        if not template_path.is_dir():
            print(error(f"Template '{args.template}' not found at {template_path}"), file=sys.stderr)
            print(info(f"Available templates: {', '.join(p.name for p in (workspace / 'templates').iterdir() if p.is_dir()) or 'none'}"), file=sys.stderr)
            return 1
        print(info(f"Creating project '{args.name}' with template '{args.template}'"))
        shutil.copytree(template_path, project_path)
        print(info("Copied full template (backend + frontend)"))
    else:
        # Scaffold-only mode: create minimal project structure
        print(info(f"Creating project '{args.name}' (scaffold only)"))
        project_path.mkdir(parents=True, exist_ok=True)
        # Copy .gitignore from default template for basic hygiene
        default_template = workspace / "templates" / "nestjs-vue"
        src_gitignore = default_template / ".gitignore"
        if src_gitignore.exists():
            shutil.copy2(src_gitignore, project_path / ".gitignore")
        # Create generic README
        (project_path / "README.md").write_text(
            f"# {args.name}\n\n"
            "Project scaffold created by Harness.\n\n"
            "## Next Steps\n\n"
            f"- Run `harness run {args.name}` to start Ralph loop\n"
            "- Or add a template: delete this project and re-run with `--template nestjs-vue`\n",
            encoding="utf-8",
        )
        print(info("Created scaffold (no backend/frontend). Use --template to add full stack."))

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

    # 4. Symlink .ralph/ from workspace root (shared content)
    workspace_ralph = workspace / ".ralph"
    project_ralph = project_path / ".ralph"
    if workspace_ralph.is_dir():
        synced = _sync_ralph_symlinks(workspace_ralph, project_ralph)
        for line in synced:
            print(info(f"  .ralph/{line}"))
        print(info("Linked .ralph/ from workspace (symlinks)"))

    # 5. Link phases/ directory
    shared_phases = workspace / "projects" / ".ralph" / "phases"
    shared_phases.mkdir(parents=True, exist_ok=True)
    project_phases_link = project_ralph / "phases"
    if project_phases_link.exists() or project_phases_link.is_symlink():
        project_phases_link.unlink()
    try:
        project_phases_link.symlink_to(shared_phases.resolve(), target_is_directory=True)
        print(info("Linked phases/ directory"))
    except OSError as e:
        print(warn(f"Could not link phases/: {e}"))

    # 6. Initialize git and create initial commit
    git_dir = project_path / ".git"
    if not git_dir.exists():
        branch_name = f"agent/{args.name}"
        init_result = subprocess.run(
            ["git", "init", "-b", branch_name],
            cwd=project_path,
            capture_output=True,
            text=True,
        )
        if init_result.returncode != 0:
            print(warn(f"git init failed: {init_result.stderr.strip()}"))
        else:
            # Configure git user for the commit (required in CI/automated environments)
            subprocess.run(
                ["git", "config", "user.email", "harness@local"],
                cwd=project_path,
                capture_output=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Harness"],
                cwd=project_path,
                capture_output=True,
            )
            # Stage and commit all template files
            add_result = subprocess.run(
                ["git", "add", "."],
                cwd=project_path,
                capture_output=True,
                text=True,
            )
            if add_result.returncode == 0:
                commit_result = subprocess.run(
                    ["git", "commit", "-m", "feat: initial project scaffold"],
                    cwd=project_path,
                    capture_output=True,
                    text=True,
                )
                if commit_result.returncode == 0:
                    print(info(f"Initialized git repository on branch '{branch_name}'"))
                    print(info("Created initial commit with template files"))
                else:
                    print(warn(f"git commit failed: {commit_result.stderr.strip()}"))
            else:
                print(warn(f"git add failed: {add_result.stderr.strip()}"))

    print(ok(f"Project '{args.name}' created at {project_path}"))
    print()
    print("Next steps:")
    print(f"  cd {project_path}")
    print(f"  harness run {args.name} 10    # Run Ralph loop")
    print()

    return 0
