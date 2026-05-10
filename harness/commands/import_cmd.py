"""harness import — import an existing project into the workspace."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from harness.colors import bold, error, info, ok, warn
from harness.discovery import find_workspace
from harness.wiki.extract import ProjectScanner, generate_analysis_markdown

_IGNORE_PATTERNS = shutil.ignore_patterns(
    "node_modules",
    "__pycache__",
    ".git",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    ".next",
    "coverage",
    ".gradle",
    "target",
    ".cache",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "*.egg-info",
    ".DS_Store",
)


def register_import(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("import", help="Import an existing project into the workspace")
    parser.add_argument("source_path", help="Path to the existing project to import")
    parser.add_argument("--name", type=str, default=None,
                        help="Project name (default: source directory name)")
    parser.set_defaults(func=handle_import)


def handle_import(args: argparse.Namespace) -> int:
    source = Path(args.source_path).resolve()
    if not source.is_dir():
        print(error(f"Source path does not exist: {source}"), file=sys.stderr)
        return 1

    # Must be inside a workspace
    workspace = find_workspace()
    if workspace is None:
        print(error("Not inside a harness workspace. Run 'harness init' first."), file=sys.stderr)
        return 1

    name = args.name or source.name
    # Sanitize name
    name = name.lower().replace(" ", "-").replace("_", "-")
    name = "".join(c for c in name if c.isalnum() or c in "-.").strip("-.")

    if not name:
        print(error("Invalid project name derived from source path."), file=sys.stderr)
        return 1

    projects_dir = workspace / "projects"
    projects_dir.mkdir(exist_ok=True)
    project_path = projects_dir / name

    if project_path.exists():
        print(error(f"Project '{name}' already exists at {project_path}"), file=sys.stderr)
        return 1

    # 1. Copy source files
    print(info(f"Importing project '{name}' from {source}"))
    try:
        shutil.copytree(source, project_path, ignore=_IGNORE_PATTERNS)
    except Exception as e:
        print(error(f"Copy failed: {e}"), file=sys.stderr)
        # Cleanup partial copy
        if project_path.exists():
            shutil.rmtree(project_path, ignore_errors=True)
        return 1
    print(info(f"  Copied source files to {project_path}"))

    # 2. Initialize harness infrastructure
    _init_harness_infrastructure(workspace, project_path, name)

    # 3. Auto-extract wiki analysis
    _auto_wiki_extract(workspace, project_path, name)

    # 4. Initialize git (if not already present)
    _init_git(project_path, name)

    print(ok(f"Project '{name}' imported successfully"))
    print()
    print("Next steps:")
    print(f"  1. Run /wiki-ingest {name}-analysis.md  # Generate wiki pages from analysis")
    print(f"  2. Run /universal-plan \"<your requirement>\"  # Plan with wiki context")
    print()

    return 0


def _init_harness_infrastructure(workspace: Path, project_path: Path, name: str) -> None:
    """Create harness runtime dirs and scaffold files."""

    # Runtime state dir: workspace/.ralph/projects/<name>/
    workspace_ralph = workspace / ".ralph"
    if workspace_ralph.is_dir():
        runtime_dir = workspace_ralph / "projects" / name
        runtime_dir.mkdir(parents=True, exist_ok=True)
        (runtime_dir / "state").mkdir(exist_ok=True)
        (runtime_dir / "logs").mkdir(exist_ok=True)
        print(info(f"  Runtime state: {runtime_dir}"))

    # IDENTITY.md (only if not already present from source)
    identity = project_path / "IDENTITY.md"
    if not identity.exists():
        # Quick scan to fill basic info
        scanner = ProjectScanner(project_path)
        analysis = scanner.scan()
        langs = ", ".join(analysis.languages) if analysis.languages else "(auto-detect)"
        fws = ", ".join(analysis.frameworks) if analysis.frameworks else "(auto-detect)"
        identity.write_text(
            f"# {name} — Identity\n\n"
            "## Tech Stack\n"
            f"- Languages: {langs}\n"
            f"- Frameworks: {fws}\n\n"
            "## Directory Structure\n"
            "(auto-generated from import)\n",
            encoding="utf-8",
        )
        print(info(f"  Created IDENTITY.md (detected: {', '.join(analysis.frameworks) or 'unknown'})"))

    # MEMORY.md
    memory = project_path / "MEMORY.md"
    if not memory.exists():
        memory.write_text(
            f"# {name} — Memory\n\n"
            "Learned decisions, lessons, and triage history for this project.\n\n",
            encoding="utf-8",
        )

    # Wiki directories (project-level)
    wiki_dir = project_path / "wiki"
    for subdir in ("sources", "pages"):
        d = wiki_dir / subdir
        d.mkdir(parents=True, exist_ok=True)
        if not (d / ".gitkeep").exists():
            (d / ".gitkeep").touch()


def _auto_wiki_extract(workspace: Path, project_path: Path, name: str) -> None:
    """Run wiki extract and save analysis source document."""
    try:
        scanner = ProjectScanner(project_path)
        analysis = scanner.scan()
        md = generate_analysis_markdown(analysis)

        sources_dir = project_path / "wiki" / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        output_path = sources_dir / f"{name}-analysis.md"
        output_path.write_text(md, encoding="utf-8")

        print(info(f"  Wiki analysis: {output_path}"))
        if analysis.frameworks:
            print(info(f"    Detected: {', '.join(analysis.frameworks)}"))
        print(info(f"    Dependencies: {len(analysis.dependencies)}, "
                   f"API routes: {len(analysis.api_routes)}, "
                   f"Models: {len(analysis.data_models)}"))
    except Exception as e:
        print(warn(f"  Wiki extract skipped: {e}"))


def _init_git(project_path: Path, name: str) -> None:
    """Initialize git repository if not already present."""
    if (project_path / ".git").is_dir():
        print(info("  Existing git repository preserved"))
        return

    branch_name = f"agent/{name}"
    result = subprocess.run(
        ["git", "init", "-b", branch_name],
        cwd=project_path,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(warn(f"  git init failed: {result.stderr.strip()}"))
        return

    subprocess.run(
        ["git", "config", "user.email", "harness@local"],
        cwd=project_path, capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Harness"],
        cwd=project_path, capture_output=True,
    )
    subprocess.run(
        ["git", "add", "."],
        cwd=project_path, capture_output=True, text=True,
    )
    commit_result = subprocess.run(
        ["git", "commit", "-m", f"chore: import existing project {name}"],
        cwd=project_path, capture_output=True, text=True,
    )
    if commit_result.returncode == 0:
        print(info(f"  Initialized git on '{branch_name}'"))
    else:
        print(warn(f"  git commit failed: {commit_result.stderr.strip()}"))
