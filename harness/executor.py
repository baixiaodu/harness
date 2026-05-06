"""Bash delegation: run ralph.sh with proper environment setup."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from harness.logger import capture_stdout_stderr, get_logger


def _load_env_harness(workspace: Path, env: dict[str, str]) -> None:
    """Load .env.harness variables into the subprocess environment."""
    env_path = workspace / ".env.harness"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            # Only inject harness/ralph related keys, don't override existing env vars
            if key.startswith(("HARNESS_", "RALPH_", "DOCKER_")) and key not in os.environ:
                env[key] = value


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
    # Runtime state lives in workspace/.ralph/projects/<name>/
    actual_runtime = templates_dir / "projects" / project_dir.name
    actual_runtime.mkdir(parents=True, exist_ok=True)

    workspace_root = templates_dir.parent

    env = os.environ.copy()
    _load_env_harness(workspace_root, env)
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

    logger = get_logger(actual_runtime) if actual_runtime.exists() else get_logger(runtime_dir)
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
        env["WORKSPACE_ROOT"] = str(templates_dir.parent)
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
    env["WORKSPACE_ROOT"] = str(templates_dir.parent)

    proc = subprocess.run(
        ["bash", str(ralph_recovery)],
        env=env,
        cwd=str(project_dir),
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    return proc.returncode


def run_sync(templates_dir: Path, _runtime_dir: Path, project_dir: Path) -> int:
    """Sync workspace .ralph/ templates from built-in harness template.

    Project-level .ralph/ no longer exists — runtime state lives in
    workspace/.ralph/projects/<name>/ instead.
    """
    from harness.commands.sync import _update_workspace_ralph

    workspace = templates_dir.parent if templates_dir.name == ".ralph" else None
    if workspace and workspace.is_dir() and (workspace / "IDENTITY.md").is_file():
        _update_workspace_ralph(workspace)
        print(f"Synced workspace .ralph/ templates")
        return 0

    print("No workspace template to sync")
    return 0
