"""Read .env.harness and provide unified config access."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.discovery import find_workspace


def _read_env_file(workspace: Path) -> dict[str, str]:
    """Parse .env.harness (if exists) into key-value pairs."""
    env_path = workspace / ".env.harness"
    result: dict[str, str] = {}
    if not env_path.exists():
        return result
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            # Strip quotes if present
            value = value.strip().strip('"').strip("'")
            result[key] = value
    return result


def _write_env_file(workspace: Path, env_vars: dict[str, str]) -> None:
    """Write key-value pairs to .env.harness, preserving comments."""
    env_path = workspace / ".env.harness"
    lines: list[str] = []

    if env_path.exists():
        # Update existing lines
        existing = _read_env_file(workspace)
        existing.update(env_vars)
        env_vars = existing
        # Rebuild from template or existing content
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                lines.append(raw_line)
                continue
            if "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
                if key in env_vars:
                    val = env_vars[key]
                    # Preserve quote style or default to double quotes
                    quote = '"'
                    if stripped.split("=", 1)[1].strip().startswith("'"):
                        quote = "'"
                    lines.append(f'{key}={quote}{val}{quote}')
                    del env_vars[key]
                else:
                    lines.append(raw_line)
            else:
                lines.append(raw_line)
        lines.append("")
    else:
        lines = [
            "# Harness Environment Variables",
            "",
        ]

    # Append any new keys not in existing file
    for key, val in env_vars.items():
        lines.append(f'{key}="{val}"')

    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _docker_available() -> bool:
    """Check if Docker daemon is accessible."""
    try:
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            timeout=5,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _prompt(text: str, default: str = "") -> str:
    """Simple stdin prompt fallback when AskUserQuestion isn't available."""
    if default:
        prompt_text = f"{text} [{default}]: "
    else:
        prompt_text = f"{text}: "
    try:
        value = input(prompt_text).strip()
        return value if value else default
    except (EOFError, KeyboardInterrupt):
        return default


class HarnessConfig:
    """Unified configuration for harness workspace."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self._env = _read_env_file(workspace)

    def get(self, key: str, default: str = "") -> str:
        """Read from .env.harness, fall back to os.environ, then default."""
        return self._env.get(key) or os.environ.get(key, default)

    @property
    def projects_dir(self) -> Path:
        return self.workspace / self.get("HARNESS_PROJECTS_DIR", "projects")

    @property
    def default_project(self) -> str:
        return self.get("HARNESS_PROJECT_NAME", "")

    @property
    def axure_dir(self) -> str:
        return self.get("HARNESS_AXURE_DIR", "projects/UI")

    @property
    def frontend_url(self) -> str:
        return self.get("HARNESS_FRONTEND_URL", "http://localhost:5173")

    @property
    def report_path(self) -> str:
        return self.get("HARNESS_REPORT_PATH", "docs/VISUAL-QA-GAP-REPORT.md")

    @property
    def branch_prefix(self) -> str:
        return self.get("HARNESS_BRANCH_PREFIX", "agent/")

    @property
    def sandbox_name(self) -> str:
        return self.get("RALPH_SANDBOX_NAME", "")

    @property
    def worktree_enabled(self) -> bool:
        val = self.get("RALPH_WORKTREE", "")
        return val in ("1", "true", "yes", "on")

    @property
    def docker_host(self) -> str:
        return self.get("DOCKER_HOST", "")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def register_config(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("config", help="Configure harness workspace settings")
    parser.add_argument("--interactive", "-i", action="store_true", help="Interactive multi-agent setup")
    parser.add_argument("--set", nargs=2, action="append", metavar=("KEY", "VALUE"),
                        help="Set a config key (can be used multiple times)")
    parser.add_argument("--get", metavar="KEY", help="Get a config value")
    parser.add_argument("--list", "-l", action="store_true", help="List all config values")
    parser.set_defaults(func=handle_config)


def _interactive_setup(workspace: Path) -> int:
    """Interactive multi-agent configuration wizard."""
    print(info("Harness Multi-Agent Configuration Wizard"))
    print(info("=" * 50))
    print()
    print("Multi-Agent mode enables parallel story execution via Docker sandbox + git worktree isolation.")
    print()

    env_vars: dict[str, str] = {}
    config = HarnessConfig(workspace)

    # Check Docker
    docker_ok = _docker_available()
    if docker_ok:
        print(ok("Docker: available"))
    else:
        print(error("Docker: not available — install Docker and ensure the daemon is running"))
        print(warn("Multi-Agent mode requires Docker. You can still use Single-Agent mode."))
        print()

    # Sandbox name
    current_sandbox = config.sandbox_name or os.environ.get("RALPH_SANDBOX_NAME", "")
    sandbox = _prompt(
        "Docker sandbox container name (leave empty to skip)",
        current_sandbox,
    )
    if sandbox:
        env_vars["RALPH_SANDBOX_NAME"] = sandbox
        print(info(f"  Sandbox: {sandbox}"))
    else:
        print(warn("  Sandbox not configured — multi-agent mode will not be available"))

    # Worktree
    current_worktree = "1" if config.worktree_enabled else "0"
    worktree = _prompt("Enable git worktree isolation? (1=yes, 0=no)", current_worktree)
    if worktree in ("1", "yes", "true", "on"):
        env_vars["RALPH_WORKTREE"] = "1"
        print(ok("  Worktree: enabled"))
    else:
        env_vars["RALPH_WORKTREE"] = "0"
        print(info("  Worktree: disabled"))

    # Docker host
    current_host = config.docker_host or os.environ.get("DOCKER_HOST", "unix:///var/run/docker.sock")
    host = _prompt("Docker host endpoint", current_host)
    if host:
        env_vars["DOCKER_HOST"] = host
        print(info(f"  Docker host: {host}"))

    # Default project
    current_project = config.default_project
    project = _prompt("Default project name (optional)", current_project)
    if project:
        env_vars["HARNESS_PROJECT_NAME"] = project
        print(info(f"  Default project: {project}"))

    # Write
    if env_vars:
        _write_env_file(workspace, env_vars)
        print()
        print(ok(f"Configuration saved to {workspace / '.env.harness'}"))
    else:
        print()
        print(info("No changes made."))

    print()
    print("Next steps:")
    if sandbox and docker_ok and worktree in ("1", "yes", "true", "on"):
        print(ok("  Multi-Agent mode is ready! Run: harness run <project>"))
    elif sandbox and not docker_ok:
        print(warn("  Install Docker and start the daemon, then run harness again."))
    else:
        print(info("  Single-Agent mode is ready. Run: harness run <project>"))
    print()

    return 0


def handle_config(args: argparse.Namespace) -> int:
    workspace = find_workspace(Path.cwd())
    if not workspace:
        print(error("Not inside a harness workspace. Run 'harness init' first."), file=sys.stderr)
        return 1

    if args.interactive:
        return _interactive_setup(workspace)

    if args.get:
        config = HarnessConfig(workspace)
        value = config.get(args.get)
        if value:
            print(value)
        return 0

    if args.set:
        env_vars: dict[str, str] = {}
        for key, value in args.set:
            env_vars[key] = value
        _write_env_file(workspace, env_vars)
        for key, value in env_vars.items():
            print(ok(f"Set {key}={value}"))
        return 0

    if args.list:
        config = HarnessConfig(workspace)
        env_path = workspace / ".env.harness"
        if env_path.exists():
            print(info(f"Config from {env_path}"))
            print()
            for key, value in sorted(config._env.items()):
                print(f"  {key}={value}")
        else:
            print(warn(f"No .env.harness found at {workspace}"))
        return 0

    # Default: run interactive setup
    return _interactive_setup(workspace)
