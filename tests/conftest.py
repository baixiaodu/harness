"""Test fixtures and path setup for Ralph library tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Add the Ralph lib directory to sys.path so we can import from `lib`
_RALPH_DIR = (
    Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
)
sys.path.insert(0, str(_RALPH_DIR))


# ---------------------------------------------------------------------------
# Fixtures: sample PRD data
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_prd_data() -> dict:
    """A minimal valid PRD with 3 sequential stories."""
    return {
        "projectName": "test-project",
        "branchName": "feat/test-feature",
        "userStories": [
            {
                "id": "US-001",
                "title": "Set up project scaffold",
                "description": "Initialize the project",
                "acceptanceCriteria": ["npm install works", "dev server starts"],
                "passes": False,
                "timeout": 300,
            },
            {
                "id": "US-002",
                "title": "Implement login page",
                "description": "Create login UI",
                "acceptanceCriteria": ["form renders", "submit works"],
                "passes": False,
                "timeout": 600,
            },
            {
                "id": "US-003",
                "title": "Implement dashboard",
                "description": "Create dashboard page",
                "acceptanceCriteria": ["charts render", "data loads"],
                "passes": False,
                "timeout": 900,
            },
        ],
    }


@pytest.fixture
def sample_prd_path(tmp_path: Path, sample_prd_data: dict) -> Path:
    """Write sample PRD to a temp file and return path."""
    path = tmp_path / "prd.json"
    path.write_text(json.dumps(sample_prd_data, indent=2), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Fixtures: state path helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def state_path(tmp_path: Path) -> Path:
    """Return a path for session-state.json in a temp directory."""
    return tmp_path / "session-state.json"


@pytest.fixture
def failure_path(tmp_path: Path) -> Path:
    """Return a path for failure-snapshot.json in a temp directory."""
    return tmp_path / "failure-snapshot.json"


@pytest.fixture
def recovery_path(tmp_path: Path) -> Path:
    """Return a path for recovery-config.json in a temp directory."""
    return tmp_path / "recovery-config.json"


@pytest.fixture
def project_dir(tmp_path: Path) -> Path:
    """Return a path simulating the project directory."""
    p = tmp_path / "project"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------------------
# Fixtures: workspace and skill directory factories
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_workspace(tmp_path: Path) -> Path:
    """Create a synthetic harness workspace with .ralph/ markers.

    Creates:
        tmp_path/workspace/IDENTITY.md
        tmp_path/workspace/.ralph/ralph-state.sh
        tmp_path/workspace/.ralph/lib/cli.py
        tmp_path/workspace/projects/
    """
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "IDENTITY.md").write_text("# Test Workspace\n", encoding="utf-8")

    ralph = ws / ".ralph"
    ralph.mkdir()
    (ralph / "ralph-state.sh").write_text("#!/bin/bash\n", encoding="utf-8")
    lib = ralph / "lib"
    lib.mkdir()
    (lib / "cli.py").write_text("", encoding="utf-8")

    (ws / "projects").mkdir()
    return ws


@pytest.fixture
def skill_dir_factory(tmp_path: Path):
    """Factory fixture that creates a skill directory with a SKILL.md.

    Usage:
        skill_dir = skill_dir_factory(parent_dir, "my-skill", name="My Skill", description="Does things")
    """

    def _create(
        parent: Path,
        name: str,
        *,
        skill_name: str | None = None,
        description: str | None = None,
        extra_lines: str = "",
    ) -> Path:
        skill_dir = parent / name
        skill_dir.mkdir(parents=True, exist_ok=True)
        parts = ["---"]
        if skill_name is not None:
            parts.append(f"name: {skill_name}")
        if description is not None:
            parts.append(f"description: {description}")
        if extra_lines:
            parts.append(extra_lines)
        parts.append("---")
        parts.append("# Skill content")
        (skill_dir / "SKILL.md").write_text("\n".join(parts) + "\n", encoding="utf-8")
        return skill_dir

    return _create
