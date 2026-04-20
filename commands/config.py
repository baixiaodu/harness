"""Read .env.harness and provide unified config access."""

from __future__ import annotations

import os
from pathlib import Path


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
    def template_dir(self) -> Path:
        return self.workspace / self.get("HARNESS_TEMPLATE_DIR", "templates/nestjs-vue")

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
