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
    """Deploy ``.ralph/<subdir>/`` by copying sources and compiling in-place.

    Steps:
      1. Copy all source files (.py + non-Python) to the destination.
      2. Run Cython compilation *in the destination* so the produced .so
         exactly matches the runtime Python ABI.
      3. On success, remove compiled .py sources (keep ``__init__.py`` and
         entry-point files that shell scripts invoke via ``python3 file.py``).
      4. If Cython is unavailable or compilation fails, keep .py sources as
         a fallback — the code still works, just without the speedup.

    This eliminates ABI-mismatch issues (cpython-314 .so on Python 3.13)
    because compilation happens on the target machine.
    """
    from harness.compile import compile_at_runtime

    # 1. Deploy source files to destination
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name == '__pycache__':
            continue
        if item.is_dir():
            # Subdirectories (e.g. lib/rules/) — shallow copy, not recursive
            # because COMPILED_SUBDIRS only covers top-level dirs under .ralph/
            sub_dst = dst / item.name
            sub_dst.mkdir(parents=True, exist_ok=True)
            for sub_item in item.iterdir():
                if sub_item.name == '__pycache__':
                    continue
                shutil.copy2(sub_item, sub_dst / sub_item.name)
            continue
        dst_item = dst / item.name
        if dst_item.exists() and not force:
            continue
        shutil.copy2(item, dst_item)

    # 2. Compile .py → .so in-place (runtime compilation for exact ABI match)
    compiled = compile_at_runtime(dst, entry_points=_ENTRY_POINT_PY)

    if compiled:
        so_count = len(list(dst.glob("*.so"))) + len(list(dst.glob("*.pyd")))
        py_count = len(list(dst.glob("*.py")))
        print(info(f"  .ralph/{subdir}/: {so_count} .so + {py_count} .py (source kept for cross-version recompile)"))
    else:
        py_count = len(list(dst.glob("*.py")))
        print(warn(
            f"  .ralph/{subdir}/: {py_count} .py (Cython unavailable — using source)"
        ))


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
    parser.add_argument("--no-dashboard", action="store_true", help="Do not auto-start dashboard")
    parser.add_argument("--dashboard-port", type=int, default=8484, help="Dashboard port (default: 8484)")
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

    # --- Deploy dashboard SPA into workspace ---
    dashboard_src = Path(__file__).parent.parent / "data" / "dashboard" / "dist"
    dashboard_dst = target / "dashboard"
    if dashboard_src.is_dir():
        if dashboard_dst.exists() and force:
            shutil.rmtree(dashboard_dst)
        if not dashboard_dst.exists():
            shutil.copytree(dashboard_src, dashboard_dst)
            print(ok(f"Dashboard deployed to {dashboard_dst}"))
    else:
        print(warn(f"Dashboard dist not found at {dashboard_src} — skipping"))

    # --- Copy .env.harness.example to .env.harness if not exists ---
    env_example = target / ".env.harness.example"
    env_file = target / ".env.harness"
    if env_example.exists() and not env_file.exists():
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
    if args.no_dashboard:
        print(f"  harness dashboard         # Start the dashboard server")
    print(f"  harness config            # Re-run configuration wizard")
    print(f"  harness doctor            # Check dependencies")
    print()

    # --- Auto-start dashboard ---
    if not args.no_dashboard:
        _auto_start_dashboard(target, args.dashboard_port)

    return 0


def _auto_start_dashboard(target: Path, port: int) -> None:
    """Start the Ralph Dashboard in the background for the newly initialized workspace."""
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
    except ImportError:
        print(warn("Dashboard dependencies not installed. Install with: pip install harness[dashboard]"))
        print(info("  Then run: harness dashboard"))
        return

    import subprocess
    import os
    import time

    # Write .env.harness with dashboard port if not already set
    env_file = target / ".env.harness"
    if env_file.exists():
        content = env_file.read_text()
        if "HARNESS_DASHBOARD_PORT" not in content:
            with open(env_file, "a") as f:
                f.write(f"\nHARNESS_DASHBOARD_PORT={port}\nHARNESS_DASHBOARD_HOST=0.0.0.0\n")
    else:
        env_file.write_text(f"HARNESS_DASHBOARD_PORT={port}\nHARNESS_DASHBOARD_HOST=0.0.0.0\n")

    url = f"http://127.0.0.1:{port}"

    # Check if already running on this port
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect(("127.0.0.1", port))
        sock.close()
        print(info(f"Dashboard already running at {url}"))
        return
    except (ConnectionRefusedError, OSError):
        pass
    finally:
        sock.close()

    log_dir = target / ".ralph" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "dashboard.log"

    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).parent.parent.parent)

    try:
        proc = subprocess.Popen(
            [sys.executable, "-m", "harness", "dashboard", "--port", str(port), "--host", "0.0.0.0",
             "--no-open", "--workspace", str(target)],
            cwd=str(target),
            env=env,
            stdout=open(str(log_file), "a"),
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except Exception as e:
        print(warn(f"Failed to start dashboard: {e}"))
        return

    # Wait briefly for startup
    time.sleep(2)
    if proc.poll() is not None:
        print(warn(f"Dashboard failed to start (exit code {proc.returncode}). Check: {log_file}"))
        return

    print(ok(f"Dashboard started at {url}"))
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass
