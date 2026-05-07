"""Independent quality gate — verify agent's quality claims externally.

The agent self-reports ``passes: true`` after running tests/lint/typecheck.
This module independently re-executes those commands to catch false positives
(e.g., agent skipped tests, wrote wrong assertions, or ignored type errors).

Detection strategy:
  - package.json scripts: lint, test, typecheck, type-check
  - pyproject.toml: pytest, flake8, mypy, ruff
  - Makefile: lint, test, typecheck targets
  - go.mod: go test, go vet
  - No commands found → passed=True (no gate to enforce)
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from lib.schemas import QualityCheckResult

_TIMEOUT = 120  # seconds per command
_MAX_OUTPUT = 2000  # chars of output to capture


def detect_quality_commands(project_dir: Path) -> dict[str, str]:
    """Auto-detect lint/test/typecheck commands from project config files."""
    commands: dict[str, str] = {}

    # package.json (Node/TS projects)
    pkg = project_dir / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            scripts = data.get("scripts", {})
            if "lint" in scripts:
                commands["lint"] = f"npm run lint"
            if "test" in scripts:
                commands["test"] = "npm test"
            for key in ("typecheck", "type-check"):
                if key in scripts:
                    commands["typecheck"] = f"npm run {key}"
                    break
        except (json.JSONDecodeError, OSError):
            pass

    # pyproject.toml (Python projects)
    pyproject = project_dir / "pyproject.toml"
    if pyproject.exists():
        text = pyproject.read_text(encoding="utf-8")
        if "[tool.pytest" in text or "pytest" in text:
            commands.setdefault("test", "python -m pytest")
        if "[tool.mypy" in text or "mypy" in text:
            commands.setdefault("typecheck", "python -m mypy .")
        if "[tool.ruff" in text:
            commands.setdefault("lint", "python -m ruff check .")
        elif "[tool.flake8" in text:
            commands.setdefault("lint", "python -m flake8 .")

    # Makefile
    makefile = project_dir / "Makefile"
    if makefile.exists():
        try:
            mk_text = makefile.read_text(encoding="utf-8")
            for target in ("lint", "test", "typecheck"):
                if f"\n{target}:" in mk_text or f"\n{target} " in mk_text:
                    commands.setdefault(target, f"make {target}")
        except OSError:
            pass

    # go.mod
    if (project_dir / "go.mod").exists():
        commands.setdefault("test", "go test ./...")
        commands.setdefault("lint", "go vet ./...")

    return commands


def run_quality_check(
    project_dir: Path,
    commands: dict[str, str],
) -> QualityCheckResult:
    """Execute quality commands independently and report results."""
    if not commands:
        return QualityCheckResult(passed=True, summary="No quality commands detected")

    checks: dict[str, bool] = {}
    output: dict[str, str] = {}
    failed: list[str] = []

    for name, cmd in commands.items():
        try:
            result = subprocess.run(
                cmd,
                shell=True,
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                timeout=_TIMEOUT,
            )
            passed = result.returncode == 0
            combined = result.stdout[-_MAX_OUTPUT:] + result.stderr[-_MAX_OUTPUT:]
            checks[name] = passed
            output[name] = combined.strip()
            if not passed:
                failed.append(name)
        except subprocess.TimeoutExpired:
            checks[name] = False
            output[name] = f"TIMEOUT after {_TIMEOUT}s"
            failed.append(name)
        except (OSError, Exception) as exc:
            checks[name] = False
            output[name] = str(exc)[:200]
            failed.append(name)

    summary = (
        f"All {len(commands)} quality checks passed"
        if not failed
        else f"Failed: {', '.join(failed)} ({len(failed)}/{len(commands)} checks)"
    )

    return QualityCheckResult(
        passed=len(failed) == 0,
        checks=checks,
        output=output,
        summary=summary,
    )
