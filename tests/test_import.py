"""Tests for harness import command."""

import json
from pathlib import Path

import pytest

from harness.commands.import_cmd import handle_import


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Create a minimal harness workspace."""
    ws = tmp_path / "workspace"
    ws.mkdir()
    ralph_dir = ws / ".ralph"
    ralph_dir.mkdir()
    (ralph_dir / "ralph-state.sh").write_text("#!/bin/bash\n", encoding="utf-8")
    (ws / "IDENTITY.md").write_text("# Test Workspace\n", encoding="utf-8")
    (ws / "wiki" / "sources").mkdir(parents=True)
    (ws / "wiki" / "pages").mkdir(parents=True)
    return ws


@pytest.fixture
def source_project(tmp_path: Path) -> Path:
    """Create a source project to import."""
    src = tmp_path / "my-app"
    src.mkdir()
    pkg = {
        "name": "my-app",
        "version": "1.0.0",
        "dependencies": {"express": "^4.18.0"},
        "scripts": {"start": "node server.js"},
    }
    (src / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
    (src / "server.js").write_text("const app = require('express')()", encoding="utf-8")
    return src


class TestImportCommand:
    def test_import_creates_project_dir(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        args = type("Args", (), {"source_path": str(source_project), "name": None})()
        result = handle_import(args)
        assert result == 0
        assert (workspace / "projects" / source_project.name).is_dir()

    def test_import_with_custom_name(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        args = type("Args", (), {"source_path": str(source_project), "name": "custom-name"})()
        result = handle_import(args)
        assert result == 0
        assert (workspace / "projects" / "custom-name").is_dir()

    def test_import_creates_runtime_state(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        name = source_project.name
        args = type("Args", (), {"source_path": str(source_project), "name": None})()
        handle_import(args)
        runtime_dir = workspace / ".ralph" / "projects" / name
        assert runtime_dir.is_dir()
        assert (runtime_dir / "state").is_dir()
        assert (runtime_dir / "logs").is_dir()

    def test_import_creates_identity(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        name = source_project.name
        args = type("Args", (), {"source_path": str(source_project), "name": None})()
        handle_import(args)
        identity = workspace / "projects" / name / "IDENTITY.md"
        assert identity.exists()
        content = identity.read_text(encoding="utf-8")
        assert name in content

    def test_import_creates_memory(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        name = source_project.name
        args = type("Args", (), {"source_path": str(source_project), "name": None})()
        handle_import(args)
        assert (workspace / "projects" / name / "MEMORY.md").exists()

    def test_import_creates_wiki_analysis(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        name = source_project.name
        args = type("Args", (), {"source_path": str(source_project), "name": None})()
        handle_import(args)
        analysis = workspace / "projects" / name / "wiki" / "sources" / f"{name}-analysis.md"
        assert analysis.exists()
        content = analysis.read_text(encoding="utf-8")
        assert f"# Codebase Analysis: {name}" in content

    def test_import_copies_source_files(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        name = source_project.name
        args = type("Args", (), {"source_path": str(source_project), "name": None})()
        handle_import(args)
        project_dir = workspace / "projects" / name
        assert (project_dir / "package.json").exists()
        assert (project_dir / "server.js").exists()

    def test_import_rejects_nonexistent_source(self, workspace: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        args = type("Args", (), {"source_path": "/nonexistent/path", "name": None})()
        result = handle_import(args)
        assert result == 1

    def test_import_rejects_duplicate_project(self, workspace: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(workspace)
        args1 = type("Args", (), {"source_path": str(source_project), "name": None})()
        handle_import(args1)
        # Second import should fail
        args2 = type("Args", (), {"source_path": str(source_project), "name": None})()
        result = handle_import(args2)
        assert result == 1

    def test_import_outside_workspace_fails(self, tmp_path: Path, source_project: Path, monkeypatch) -> None:
        monkeypatch.chdir(tmp_path)  # Not a workspace
        args = type("Args", (), {"source_path": str(source_project), "name": None})()
        result = handle_import(args)
        assert result == 1
