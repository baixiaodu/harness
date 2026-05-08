"""harness init — initialize a full harness workspace."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.discovery import find_workspace
from harness.skill_manager import (
    backup_conflicting_skills,
    detect_conflicts,
    format_conflict_report,
)


# Entry-point .py files invoked directly via ``python3 file.py`` by shell scripts.
# These must be copied even when compiled .so artifacts exist, because
# ``python3 <path>.py`` requires an actual .py file on disk.
_ENTRY_POINT_PY: set[str] = {"cli.py", "rule_loader.py"}


def _copy_compiled_subdir(src: Path, dst: Path, subdir: str, force: bool) -> None:
    """Copy a ``.ralph/<subdir>/`` tree using compiled .so artifacts when available.

    Falls back to deploying .py sources if no compiled artifacts exist for
    the current platform+Python ABI. ``force`` only matters on the .py
    fallback path (controls overwrite of existing destination files).
    """
    from harness.compile import (
        get_compiled_subdir,
        get_platform_key,
        get_python_tag,
        iter_compiled_artifacts,
    )

    compiled_dir = get_compiled_subdir(subdir)

    if compiled_dir is None:
        # No compiled artifacts for this platform+Python — copy .py as-is (fallback)
        if not dst.exists():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        elif force:
            shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        else:
            for item in src.iterdir():
                if item.name == '__pycache__':
                    continue
                _copy_template(item, dst / item.name, force=force)
        print(warn(
            f"No pre-compiled .so for .ralph/{subdir}/ "
            f"({get_python_tag()} on {get_platform_key()}) — deploying .py sources"
        ))
        return

    dst.mkdir(parents=True, exist_ok=True)

    # Copy compiled artifacts matching the current Python ABI tag only
    for artifact in iter_compiled_artifacts(compiled_dir):
        shutil.copy2(artifact, dst / artifact.name)

    # Copy __init__.py (required for package imports)
    init_py = src / "__init__.py"
    if init_py.exists():
        shutil.copy2(init_py, dst / "__init__.py")

    # Copy entry-point .py files that shell scripts invoke directly via python3
    for entry_py in _ENTRY_POINT_PY:
        src_py = src / entry_py
        if src_py.exists():
            shutil.copy2(src_py, dst / entry_py)

    # Copy .py source files as ABI fallback — when runtime Python minor version
    # doesn't match the compiled extension ABI tag, Python automatically skips
    # the .so and loads the .py source instead.
    for py_file in sorted(src.glob("*.py")):
        if py_file.name == "__init__.py" or py_file.name in _ENTRY_POINT_PY:
            continue
        shutil.copy2(py_file, dst / py_file.name)

    # Copy non-Python files (e.g. resolve.sh)
    for item in src.iterdir():
        if item.suffix not in (".py", ".pyc", ".pyo", ".c") and not item.is_dir():
            shutil.copy2(item, dst / item.name)

    so_count = len(list(dst.glob("*.so"))) + len(list(dst.glob("*.pyd")))
    py_count = len(list(dst.glob("*.py")))
    print(info(f"  .ralph/{subdir}/: {so_count} compiled .so + {py_count} .py"))


def _copy_compiled_lib(src: Path, dst: Path, force: bool) -> None:
    """Backward-compat wrapper — delegates to ``_copy_compiled_subdir(... 'lib' ...)``."""
    _copy_compiled_subdir(src, dst, "lib", force)


def _get_builtin_template() -> Path:
    """Return the path to the built-in workspace template."""
    harness_pkg = Path(__file__).parent.parent
    template = harness_pkg / "data" / "workspace"
    if not template.is_dir():
        raise RuntimeError(f"Built-in workspace template not found at {template}")
    return template


def _copy_template(src: Path, dst: Path, force: bool = False) -> None:
    """Recursively copy src to dst, optionally overwriting."""
    # Special handling for compileable .ralph/ subdirs (lib/, extensions/) —
    # use compiled .so when available
    from harness.compile import COMPILED_SUBDIRS

    if src.is_dir() and src.name in COMPILED_SUBDIRS and ".ralph" in str(dst):
        _copy_compiled_subdir(src, dst, src.name, force)
        return

    if src.is_dir():
        # For .ralph/ directory, always iterate items (never shutil.copytree)
        # so that lib/ child gets the compiled .so treatment
        if src.name == ".ralph" or ".ralph" in str(dst):
            dst.mkdir(parents=True, exist_ok=True)
            for item in src.iterdir():
                if item.name == '__pycache__':
                    continue
                _copy_template(item, dst / item.name, force=force)
        elif not dst.exists():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        elif force:
            shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        else:
            # dst exists and not force — merge: copy missing files / overwrite existing
            for item in src.iterdir():
                if item.name == '__pycache__':
                    continue
                _copy_template(item, dst / item.name, force=force)
    else:
        if dst.exists() and not force:
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def register_init(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("init", help="Initialize a harness workspace")
    parser.add_argument("path", nargs="?", default=".", help="Target directory (default: current)")
    parser.add_argument("--template", help="Custom workspace template (directory path or git URL)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing files")
    parser.set_defaults(func=handle_init)


def handle_init(args: argparse.Namespace) -> int:
    target = Path(args.path).resolve()
    force = args.force

    # Check if target already looks like a workspace
    # Must match find_workspace() conditions: .ralph/ + ralph-state.sh + IDENTITY.md
    has_ralph = (target / ".ralph").is_dir()
    has_state = (target / ".ralph" / "ralph-state.sh").is_file()
    has_identity = (target / "IDENTITY.md").is_file()

    if not force and has_ralph and has_state and has_identity:
        print(error(f"Target {target} already looks like a harness workspace."), file=sys.stderr)
        print(info("Use --force to overwrite, or 'harness sync' to update."), file=sys.stderr)
        return 1

    # If partially initialized (e.g. ralph-state.sh missing), warn but continue
    if has_ralph and not has_state:
        print(warn(f"Target {target} has .ralph/ but missing ralph-state.sh — re-copying..."))

    # Determine source template
    if args.template:
        src = Path(args.template)
        if not src.is_dir():
            print(error(f"Template directory not found: {args.template}"), file=sys.stderr)
            return 1
    else:
        try:
            src = _get_builtin_template()
        except RuntimeError as e:
            print(error(str(e)), file=sys.stderr)
            return 1

    print(info(f"Initializing harness workspace at {target}"))
    print(info(f"Using template: {src}"))

    target.mkdir(parents=True, exist_ok=True)

    # Copy all template contents
    for item in src.iterdir():
        dest = target / item.name
        try:
            _copy_template(item, dest, force=force)
        except Exception as e:
            print(warn(f"Skipped {item.name}: {e}"))

    print()
    print(ok(f"Harness workspace initialized at {target}"))
    print()

    # --- Ensure wiki directories exist (knowledge base skeleton) ---
    wiki_dir = target / "wiki"
    for subdir in ("sources", "pages"):
        d = wiki_dir / subdir
        d.mkdir(parents=True, exist_ok=True)
        if not (d / ".gitkeep").exists():
            (d / ".gitkeep").touch()

    # --- Skill conflict detection ---
    print(info("Checking for skill conflicts with user-level skills..."))
    conflict_report = detect_conflicts(target)
    if conflict_report.conflicts:
        print(warn(f"Found {len(conflict_report.conflicts)} conflicting user-level skill(s)."))
        print(info("Auto-backing up conflicting skills to ~/.claude/skills/.harness-backup/"))
        conflict_report = backup_conflicting_skills(conflict_report)
        print(format_conflict_report(conflict_report))
    else:
        print(ok("No skill conflicts detected."))

    # --- Copy .env.harness.example to .env.harness if not exists ---
    env_example = target / ".env.harness.example"
    env_file = target / ".env.harness"
    if env_example.exists() and not env_file.exists():
        import shutil
        shutil.copy2(env_example, env_file)
        print(info(f"Created {env_file} from template"))

    # --- Interactive multi-agent setup offer ---
    print()
    print(info("Multi-Agent mode enables parallel story execution via Docker sandbox + git worktree."))
    print(info("It requires: Docker daemon, a sandbox container, and git worktree isolation."))
    try:
        answer = input("  Configure multi-agent mode now? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        answer = "n"
    if answer in ("y", "yes"):
        from harness.commands.config import _interactive_setup
        _interactive_setup(target)

    print()
    print("Next steps:")
    print(f"  cd {target}")
    print(f"  harness new my-app        # Create a new project")
    print(f"  harness config            # Re-run configuration wizard")
    print(f"  harness doctor            # Check dependencies")
    print()

    return 0
