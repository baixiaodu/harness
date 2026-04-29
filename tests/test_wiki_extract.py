"""Tests for harness wiki extract — ProjectScanner and analysis generation."""

import json
from pathlib import Path

import pytest

from harness.wiki.extract import (
    Dependency,
    ProjectAnalysis,
    ProjectScanner,
    generate_analysis_json,
    generate_analysis_markdown,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def node_project(tmp_path: Path) -> Path:
    """Create a minimal Next.js project structure."""
    pkg = {
        "name": "test-next-app",
        "version": "1.0.0",
        "dependencies": {
            "next": "14.0.0",
            "react": "18.2.0",
            "prisma": "^5.7.0",
        },
        "devDependencies": {
            "jest": "^29.7.0",
            "typescript": "^5.3.0",
        },
        "scripts": {
            "dev": "next dev",
            "build": "next build",
            "test": "jest",
        },
    }
    (tmp_path / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")

    # Next.js app router API route
    api_dir = tmp_path / "app" / "api" / "users"
    api_dir.mkdir(parents=True)
    (api_dir / "route.ts").write_text("export async function GET() {}", encoding="utf-8")

    # Prisma schema
    prisma_dir = tmp_path / "prisma"
    prisma_dir.mkdir()
    (prisma_dir / "schema.prisma").write_text(
        'generator client {\n  provider = "prisma-client-js"\n}\n\n'
        "model User {\n  id    Int    @id @default(autoincrement())\n"
        "  email String @unique\n  name  String?\n}\n",
        encoding="utf-8",
    )

    # Config files
    (tmp_path / "Dockerfile").write_text("FROM node:18", encoding="utf-8")
    (tmp_path / ".env.example").write_text("DATABASE_URL=xxx", encoding="utf-8")

    # node_modules (should be ignored)
    nm = tmp_path / "node_modules" / "some-pkg"
    nm.mkdir(parents=True)
    (nm / "index.js").write_text("module.exports = {}", encoding="utf-8")

    return tmp_path


@pytest.fixture
def python_project(tmp_path: Path) -> Path:
    """Create a minimal Python project with pyproject.toml."""
    pyproject = (
        "[project]\n"
        'name = "test-api"\n'
        'version = "0.1.0"\n'
        'dependencies = [\n'
        '    "fastapi>=0.100",\n'
        '    "uvicorn>=0.20",\n'
        '    "sqlalchemy>=2.0",\n'
        "]\n\n"
        "[project.optional-dependencies]\n"
        'dev = [\n'
        '    "pytest>=7.0",\n'
        '    "ruff>=0.1",\n'
        "]\n"
    )
    (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    (tmp_path / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()", encoding="utf-8")

    # FastAPI routes
    (tmp_path / "main.py").write_text(
        'from fastapi import FastAPI\napp = FastAPI()\n\n'
        '@app.get("/users")\ndef list_users(): pass\n\n'
        '@app.post("/users")\ndef create_user(): pass\n',
        encoding="utf-8",
    )

    return tmp_path


@pytest.fixture
def go_project(tmp_path: Path) -> Path:
    """Create a minimal Go project."""
    (tmp_path / "go.mod").write_text(
        "module github.com/example/myapp\n\ngo 1.21\n\n"
        "require (\n\tgithub.com/gin-gonic/gin v1.9.0\n)\n",
        encoding="utf-8",
    )
    cmd_dir = tmp_path / "cmd"
    cmd_dir.mkdir()
    (cmd_dir / "main.go").write_text("package main\nfunc main() {}", encoding="utf-8")
    return tmp_path


@pytest.fixture
def unknown_project(tmp_path: Path) -> Path:
    """A project with no recognizable markers."""
    (tmp_path / "readme.txt").write_text("Hello world", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.c").write_text("int main() { return 0; }", encoding="utf-8")
    return tmp_path


# ---------------------------------------------------------------------------
# ProjectScanner tests
# ---------------------------------------------------------------------------

class TestProjectScanner:
    def test_node_project_type(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert analysis.project_type == "node"

    def test_node_frameworks(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert any("Next.js" in fw for fw in analysis.frameworks)
        assert any("React" in fw for fw in analysis.frameworks)

    def test_node_languages(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert "TypeScript" in analysis.languages
        assert "JavaScript" in analysis.languages

    def test_node_dependencies(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        dep_names = [d.name for d in analysis.dependencies]
        assert "next" in dep_names
        assert "jest" in dep_names
        core = [d for d in analysis.dependencies if not d.dev]
        dev = [d for d in analysis.dependencies if d.dev]
        assert len(core) >= 3
        assert len(dev) >= 2

    def test_node_build_tools(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        # Jest is a test framework, not build tool
        assert "Jest" in analysis.test_frameworks

    def test_node_data_models(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert any("Prisma" in dm for dm in analysis.data_models)
        assert any("User" in dm for dm in analysis.data_models)

    def test_node_api_routes(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert len(analysis.api_routes) >= 1
        assert any("users" in r for r in analysis.api_routes)

    def test_node_config_files(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert "Dockerfile" in analysis.config_files
        assert ".env.example" in analysis.config_files

    def test_node_scripts(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert "dev" in analysis.scripts
        assert "build" in analysis.scripts

    def test_directory_tree_excludes_node_modules(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert "node_modules" not in analysis.directory_tree

    def test_directory_tree_includes_app(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        assert "app" in analysis.directory_tree

    def test_python_project_type(self, python_project: Path) -> None:
        scanner = ProjectScanner(python_project)
        analysis = scanner.scan()
        assert analysis.project_type == "python"

    def test_python_frameworks(self, python_project: Path) -> None:
        scanner = ProjectScanner(python_project)
        analysis = scanner.scan()
        assert any("FastAPI" in fw for fw in analysis.frameworks)

    def test_python_dependencies(self, python_project: Path) -> None:
        scanner = ProjectScanner(python_project)
        analysis = scanner.scan()
        dep_names = [d.name for d in analysis.dependencies]
        assert "fastapi" in dep_names

    def test_python_api_routes(self, python_project: Path) -> None:
        scanner = ProjectScanner(python_project)
        analysis = scanner.scan()
        assert any("/users" in r for r in analysis.api_routes)

    def test_go_project_type(self, go_project: Path) -> None:
        scanner = ProjectScanner(go_project)
        analysis = scanner.scan()
        assert analysis.project_type == "go"

    def test_go_dependencies(self, go_project: Path) -> None:
        scanner = ProjectScanner(go_project)
        analysis = scanner.scan()
        dep_names = [d.name for d in analysis.dependencies]
        assert any("gin" in n for n in dep_names)

    def test_unknown_project_type(self, unknown_project: Path) -> None:
        scanner = ProjectScanner(unknown_project)
        analysis = scanner.scan()
        assert analysis.project_type == "unknown"

    def test_max_depth_respected(self, node_project: Path) -> None:
        # Create deeply nested structure
        deep = node_project / "a" / "b" / "c" / "d" / "e" / "f"
        deep.mkdir(parents=True)
        (deep / "file.txt").write_text("deep", encoding="utf-8")

        scanner = ProjectScanner(node_project, max_depth=2)
        analysis = scanner.scan()
        # Deep file should not appear in tree
        assert "file.txt" not in analysis.directory_tree


# ---------------------------------------------------------------------------
# Output generation tests
# ---------------------------------------------------------------------------

class TestMarkdownGeneration:
    def test_generates_valid_markdown(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        md = generate_analysis_markdown(analysis)

        assert f"# Codebase Analysis: {node_project.name}" in md
        assert "## Project Overview" in md
        assert "## Directory Structure" in md
        assert "## Core Dependencies" in md
        assert "## Dev Dependencies" in md
        assert "## Configuration" in md

    def test_includes_frameworks(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        md = generate_analysis_markdown(analysis)
        assert "Next.js" in md

    def test_empty_analysis(self, tmp_path: Path) -> None:
        analysis = ProjectAnalysis(name="empty-project")
        md = generate_analysis_markdown(analysis)
        assert "# Codebase Analysis: empty-project" in md
        assert "## Project Overview" in md


class TestJsonGeneration:
    def test_generates_valid_json(self, node_project: Path) -> None:
        scanner = ProjectScanner(node_project)
        analysis = scanner.scan()
        data = generate_analysis_json(analysis)

        assert data["name"] == node_project.name
        assert data["project_type"] == "node"
        assert isinstance(data["dependencies"], list)
        assert isinstance(data["api_routes"], list)
        assert isinstance(data["frameworks"], list)
        # Verify serializable
        json.dumps(data)
