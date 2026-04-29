"""Tests for harness.discovery — workspace and project path resolution."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from harness.discovery import (
    _env_projects_dir,
    _env_workspace,
    find_project,
    find_project_dir,
    find_runtime_dir,
    find_templates_dir,
    find_workspace,
    find_workspace_root,
    get_default_project,
)


# ---------------------------------------------------------------------------
# TestEnvWorkspace
# ---------------------------------------------------------------------------


class TestEnvWorkspace:
    def test_set_and_exists(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("HARNESS_WORKSPACE", str(tmp_path))
        assert _env_workspace() == tmp_path.resolve()

    def test_set_but_nonexistent(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("HARNESS_WORKSPACE", str(tmp_path / "nope"))
        assert _env_workspace() is None

    def test_not_set(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        assert _env_workspace() is None

    def test_set_to_file_not_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        f = tmp_path / "afile"
        f.write_text("x")
        monkeypatch.setenv("HARNESS_WORKSPACE", str(f))
        assert _env_workspace() is None


# ---------------------------------------------------------------------------
# TestEnvProjectsDir
# ---------------------------------------------------------------------------


class TestEnvProjectsDir:
    def test_set_and_exists(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        p = tmp_path / "myprojects"
        p.mkdir()
        monkeypatch.setenv("HARNESS_PROJECTS_DIR", str(p))
        assert _env_projects_dir() == p.resolve()

    def test_falls_back_to_workspace_projects(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECTS_DIR", raising=False)
        ws = tmp_path / "ws"
        ws.mkdir()
        (ws / "projects").mkdir()
        result = _env_projects_dir(workspace=ws)
        assert result == ws / "projects"

    def test_no_workspace_no_env(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECTS_DIR", raising=False)
        assert _env_projects_dir() is None

    def test_env_set_but_missing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("HARNESS_PROJECTS_DIR", str(tmp_path / "nope"))
        assert _env_projects_dir() is None


# ---------------------------------------------------------------------------
# TestFindWorkspace
# ---------------------------------------------------------------------------


class TestFindWorkspace:
    def test_finds_workspace_from_child(self, fake_workspace: Path):
        child = fake_workspace / "projects" / "myapp"
        child.mkdir(parents=True)
        assert find_workspace(cwd=child) == fake_workspace

    def test_env_var_bypasses_walk(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("HARNESS_WORKSPACE", str(fake_workspace))
        assert find_workspace(cwd=Path("/nonexistent")) == fake_workspace.resolve()

    def test_no_workspace_returns_none(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        deep = tmp_path / "a" / "b" / "c"
        deep.mkdir(parents=True)
        assert find_workspace(cwd=deep) is None

    def test_missing_identity_not_workspace(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        ralph = tmp_path / ".ralph"
        ralph.mkdir()
        (ralph / "ralph-state.sh").write_text("#!/bin/bash\n")
        assert find_workspace(cwd=tmp_path) is None

    def test_missing_ralph_state_not_workspace(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        (tmp_path / "IDENTITY.md").write_text("# ws\n")
        (tmp_path / ".ralph").mkdir()
        assert find_workspace(cwd=tmp_path) is None


# ---------------------------------------------------------------------------
# TestFindTemplatesDir
# ---------------------------------------------------------------------------


class TestFindTemplatesDir:
    def test_finds_ralph_with_state_and_cli(self, fake_workspace: Path):
        child = fake_workspace / "projects" / "app"
        child.mkdir(parents=True)
        result = find_templates_dir(cwd=child)
        assert result == fake_workspace / ".ralph"

    def test_env_uses_workspace_ralph(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("HARNESS_WORKSPACE", str(fake_workspace))
        result = find_templates_dir(cwd=Path("/nowhere"))
        assert result == fake_workspace / ".ralph"

    def test_fallback_to_state_only(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        ralph = tmp_path / ".ralph"
        ralph.mkdir()
        (ralph / "ralph-state.sh").write_text("#!/bin/bash\n")
        # No lib/cli.py — should fallback to state-only match
        result = find_templates_dir(cwd=tmp_path)
        assert result == ralph

    def test_returns_none_nothing_found(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        assert find_templates_dir(cwd=tmp_path) is None


# ---------------------------------------------------------------------------
# TestFindRuntimeDir
# ---------------------------------------------------------------------------


class TestFindRuntimeDir:
    def test_with_project_name(self, fake_workspace: Path):
        runtime = fake_workspace / ".ralph" / "projects" / "myapp"
        runtime.mkdir(parents=True)
        (runtime / "prd.json").write_text('{}')
        result = find_runtime_dir(cwd=fake_workspace, project_name="myapp")
        assert result == runtime

    def test_with_project_name_no_prd_still_returns(self, fake_workspace: Path):
        runtime = fake_workspace / ".ralph" / "projects" / "myapp"
        runtime.mkdir(parents=True)
        result = find_runtime_dir(cwd=fake_workspace, project_name="myapp")
        assert result == runtime

    def test_no_project_name_infers_from_cwd(self, fake_workspace: Path):
        runtime = fake_workspace / ".ralph" / "projects" / "myapp"
        runtime.mkdir(parents=True)
        (runtime / "prd.json").write_text('{}')
        child = fake_workspace / "projects" / "myapp" / "src"
        child.mkdir(parents=True)
        result = find_runtime_dir(cwd=child)
        assert result is not None
        assert result.name == "myapp"

    def test_returns_none_no_workspace(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        assert find_runtime_dir(cwd=tmp_path) is None


# ---------------------------------------------------------------------------
# TestFindProjectDir
# ---------------------------------------------------------------------------


class TestFindProjectDir:
    def test_finds_git_root(self, tmp_path: Path):
        git_dir = tmp_path / "myproject"
        git_dir.mkdir()
        (git_dir / ".git").mkdir()
        child = git_dir / "src"
        child.mkdir()
        assert find_project_dir(cwd=child) == git_dir

    def test_finds_package_json(self, tmp_path: Path):
        proj = tmp_path / "proj"
        proj.mkdir()
        (proj / "package.json").write_text('{}')
        child = proj / "lib"
        child.mkdir()
        assert find_project_dir(cwd=child) == proj

    def test_finds_backend_dir(self, tmp_path: Path):
        proj = tmp_path / "proj"
        proj.mkdir()
        (proj / "backend").mkdir()
        child = proj / "backend" / "src"
        child.mkdir(parents=True)
        assert find_project_dir(cwd=child) == proj

    def test_finds_frontend_dir(self, tmp_path: Path):
        proj = tmp_path / "proj"
        proj.mkdir()
        (proj / "frontend").mkdir()
        child = proj / "frontend" / "src"
        child.mkdir(parents=True)
        assert find_project_dir(cwd=child) == proj

    def test_returns_cwd_as_fallback(self, tmp_path: Path):
        assert find_project_dir(cwd=tmp_path) == tmp_path


# ---------------------------------------------------------------------------
# TestFindProject
# ---------------------------------------------------------------------------


class TestFindProject:
    def test_by_name(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECTS_DIR", raising=False)
        proj = fake_workspace / "projects" / "myapp"
        proj.mkdir(parents=True)
        assert find_project(cwd=fake_workspace, name="myapp") == proj

    def test_by_name_not_found(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECTS_DIR", raising=False)
        assert find_project(cwd=fake_workspace, name="nonexistent") is None

    def test_infer_from_cwd(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECTS_DIR", raising=False)
        proj = fake_workspace / "projects" / "myapp"
        proj.mkdir(parents=True)
        child = proj / "src"
        child.mkdir()
        result = find_project(cwd=child)
        assert result == proj

    def test_no_workspace_returns_none(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        assert find_project(cwd=tmp_path) is None

    def test_env_projects_dir_overrides(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        custom = fake_workspace / "custom-projects"
        custom.mkdir()
        (custom / "myapp").mkdir()
        monkeypatch.setenv("HARNESS_PROJECTS_DIR", str(custom))
        result = find_project(cwd=fake_workspace, name="myapp")
        assert result == custom / "myapp"


# ---------------------------------------------------------------------------
# TestGetDefaultProject
# ---------------------------------------------------------------------------


class TestGetDefaultProject:
    def test_reads_from_env_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECT_NAME", raising=False)
        (tmp_path / ".env.harness").write_text("HARNESS_PROJECT_NAME=myproj\n", encoding="utf-8")
        assert get_default_project(tmp_path) == "myproj"

    def test_falls_back_to_env_var(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("HARNESS_PROJECT_NAME", "envproj")
        result = get_default_project(tmp_path)
        assert result == "envproj"

    def test_no_env_file_no_env_var(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECT_NAME", raising=False)
        assert get_default_project(tmp_path) == ""

    def test_strips_quotes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECT_NAME", raising=False)
        (tmp_path / ".env.harness").write_text('HARNESS_PROJECT_NAME="quoted"\n', encoding="utf-8")
        assert get_default_project(tmp_path) == "quoted"

    def test_skips_comments(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_PROJECT_NAME", raising=False)
        (tmp_path / ".env.harness").write_text("# comment\n\nHARNESS_PROJECT_NAME=real\n", encoding="utf-8")
        assert get_default_project(tmp_path) == "real"


# ---------------------------------------------------------------------------
# TestFindWorkspaceRoot
# ---------------------------------------------------------------------------


class TestFindWorkspaceRoot:
    def test_env_var_bypass(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("HARNESS_WORKSPACE", str(fake_workspace))
        assert find_workspace_root() == fake_workspace.resolve()

    def test_infers_from_runtime_dir(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        runtime = fake_workspace / ".ralph" / "projects" / "myapp"
        runtime.mkdir(parents=True)
        result = find_workspace_root(runtime_dir=runtime)
        assert result == fake_workspace

    def test_falls_back_to_cwd_walk(self, fake_workspace: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        child = fake_workspace / "projects" / "app"
        child.mkdir(parents=True)
        result = find_workspace_root(runtime_dir=None)
        # Result depends on actual cwd — just verify no crash
        assert result is None or isinstance(result, Path)

    def test_runtime_dir_wrong_structure(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("HARNESS_WORKSPACE", raising=False)
        bad = tmp_path / "not-a-workspace" / "projects" / "x"
        bad.mkdir(parents=True)
        result = find_workspace_root(runtime_dir=bad)
        # Won't match .ralph/ pattern, falls back to cwd walk
        assert result is None or isinstance(result, Path)
