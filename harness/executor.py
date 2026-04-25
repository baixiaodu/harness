"""Bash delegation: run ralph.sh with proper environment setup."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from harness.discovery import find_workspace_root
from harness.logger import capture_stdout_stderr, get_logger


def run_ralph(
    templates_dir: Path,
    runtime_dir: Path,
    project_dir: Path,
    tool: str = "claude",
    max_iter: int = 10,
    manifest: Path | None = None,
    phase: int | None = None,
    no_overseer: bool = False,
) -> int:
    """Execute ralph.sh with proper environment variables."""
    # Runtime state belongs in the project's .ralph/, not the templates dir.
    # If the project doesn't have a .ralph/ yet, fall back to templates (legacy).
    project_ralph = project_dir / ".ralph"
    actual_runtime = project_ralph if project_ralph.exists() else runtime_dir

    workspace_root = find_workspace_root(runtime_dir)
    if workspace_root is None:
        workspace_root = project_dir

    env = os.environ.copy()
    env["RALPH_TEMPLATES_DIR"] = str(templates_dir)
    env["RALPH_RUNTIME_DIR"] = str(actual_runtime)
    env["PROJECT_DIR"] = str(project_dir)
    env["WORKSPACE_ROOT"] = str(workspace_root)
    env["TOOL"] = tool

    # Prefer the templates dir ralph.sh
    ralph_sh = templates_dir / "ralph.sh"
    if not ralph_sh.exists():
        print(f"error: ralph.sh not found in {templates_dir}", file=sys.stderr)
        return 1

    cmd: list[str] = ["bash", str(ralph_sh), "--tool", tool]
    if manifest:
        # Manifest path must be absolute — subprocess cwd is project_dir,
        # so relative paths would resolve incorrectly.
        # Resolve relative to cwd (workspace root) since that's where the
        # user typically runs harness commands.
        if manifest.is_absolute():
            manifest_abs = manifest
        else:
            manifest_abs = (Path.cwd() / manifest).resolve()
        cmd.extend(["--manifest", str(manifest_abs)])
    if phase is not None:
        cmd.extend(["--phase", str(phase)])
    if no_overseer:
        cmd.append("--no-overseer")
    cmd.append(str(max_iter))

    logger = get_logger(actual_runtime)
    log_file = logger.get_log_dir() / "ralph.stdout.log"
    start = time.time()
    logger.info(
        "executor",
        "subprocess_start",
        {
            "cmd": cmd,
            "cwd": str(project_dir),
            "env_keys": list(env.keys()),
        },
    )

    sys.stdout.flush()
    sys.stderr.flush()
    with capture_stdout_stderr(log_file, capture=True):
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=str(project_dir),
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
        exit_code = proc.wait()

    duration_ms = int((time.time() - start) * 1000)
    logger.info(
        "executor",
        "subprocess_end",
        {
            "cmd": cmd,
            "exit_code": exit_code,
            "duration_ms": duration_ms,
        },
    )
    return exit_code


def run_bootstrap(templates_dir: Path, runtime_dir: Path, project_dir: Path) -> int:
    """Run bootstrap checks via ralph-state.sh or custom logic."""
    ralph_state = templates_dir / "ralph-state.sh"
    if ralph_state.exists():
        env = os.environ.copy()
        env["RALPH_TEMPLATES_DIR"] = str(templates_dir)
        env["RALPH_RUNTIME_DIR"] = str(runtime_dir)
        env["PROJECT_DIR"] = str(project_dir)
        env["WORKSPACE_ROOT"] = str(find_workspace_root(runtime_dir) or project_dir)
        proc = subprocess.run(
            ["bash", str(ralph_state), "--bootstrap"],
            env=env,
            cwd=str(project_dir),
            capture_output=True,
            text=True,
        )
        print(proc.stdout)
        if proc.returncode != 0:
            print(proc.stderr, file=sys.stderr)
        return proc.returncode

    # Minimal built-in bootstrap
    print("Running built-in bootstrap...")
    deps = ["claude", "jq", "tmux", "node", "docker"]
    missing: list[str] = []
    for dep in deps:
        if shutil.which(dep) is None:
            missing.append(dep)
    if missing:
        print(f"Missing dependencies: {', '.join(missing)}")
        return 1
    print("All core dependencies found.")
    return 0


def run_recover(templates_dir: Path, runtime_dir: Path, project_dir: Path) -> int:
    """Trigger recovery mode."""
    ralph_recovery = templates_dir / "ralph-recovery.sh"
    if not ralph_recovery.exists():
        print(f"error: ralph-recovery.sh not found in {templates_dir}", file=sys.stderr)
        return 1

    env = os.environ.copy()
    env["RALPH_TEMPLATES_DIR"] = str(templates_dir)
    env["RALPH_RUNTIME_DIR"] = str(runtime_dir)
    env["PROJECT_DIR"] = str(project_dir)
    env["WORKSPACE_ROOT"] = str(find_workspace_root(runtime_dir) or project_dir)

    proc = subprocess.run(
        ["bash", str(ralph_recovery)],
        env=env,
        cwd=str(project_dir),
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    return proc.returncode


def run_sync(templates_dir: Path, _runtime_dir: Path, project_dir: Path) -> int:
    """Sync .ralph/ templates to project .ralph/.

    Synchronizes the workspace .ralph/ (templates_dir) to the project's .ralph/
    target, safely handling symlinks.
    """
    from harness.commands.sync import _sync_ralph_dir, _update_workspace_ralph

    # Phase 1: Try to update workspace .ralph/ from built-in template
    # Only applies when templates_dir is inside the harness workspace
    workspace = templates_dir.parent if templates_dir.name == ".ralph" else None
    if workspace and workspace.is_dir() and (workspace / "IDENTITY.md").is_file():
        _update_workspace_ralph(workspace)

    # Phase 2: Sync workspace .ralph/ -> project .ralph/
    target = project_dir / ".ralph"
    if target.exists():
        real_target = target.resolve() if target.is_symlink() else target
        synced = _sync_ralph_dir(templates_dir, real_target)
        print(f"Synced {templates_dir} -> {target} ({len(synced)} items)")
        return 0
    # No target .ralph/ in project — copy entire dir
    import shutil
    shutil.copytree(
        templates_dir, target,
        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'),
        symlinks=False,
    )
    print(f"Copied {templates_dir} -> {target}")
    return 0
