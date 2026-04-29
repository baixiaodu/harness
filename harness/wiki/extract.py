"""Wiki extract — scan codebases and generate structured analysis documents."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Dependency:
    name: str
    version: str = ""
    dev: bool = False
    category: str = ""  # core | dev | peer


@dataclass
class ProjectAnalysis:
    name: str
    project_type: str = "unknown"  # node | python | go | java | unknown
    frameworks: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    directory_tree: str = ""
    dependencies: list[Dependency] = field(default_factory=list)
    entry_points: list[str] = field(default_factory=list)
    api_routes: list[str] = field(default_factory=list)
    data_models: list[str] = field(default_factory=list)
    config_files: list[str] = field(default_factory=list)
    test_frameworks: list[str] = field(default_factory=list)
    build_tools: list[str] = field(default_factory=list)
    scripts: dict[str, str] = field(default_factory=dict)
    raw_data: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Directory filter
# ---------------------------------------------------------------------------

_EXCLUDED_DIRS = {
    "node_modules", ".git", "__pycache__", "dist", "build", ".next",
    "coverage", ".venv", "venv", "env", ".env", "target", ".gradle",
    ".idea", ".vscode", ".cache", ".tox", ".mypy_cache", ".pytest_cache",
    "eggs", "*.egg-info", ".eggs", "site-packages",
}

_EXCLUDED_FILES = {
    ".DS_Store", "*.pyc", "*.pyo", "*.so", "*.dylib", "*.dll",
    "*.log", "*.tmp", "*.bak",
}


def _should_skip_dir(name: str) -> bool:
    return name in _EXCLUDED_DIRS or name.startswith(".")


# ---------------------------------------------------------------------------
# ProjectScanner
# ---------------------------------------------------------------------------

class ProjectScanner:
    """Scan a codebase and produce a ProjectAnalysis."""

    def __init__(self, project_path: Path, max_depth: int = 4):
        self.path = project_path.resolve()
        self.max_depth = max_depth

    def scan(self) -> ProjectAnalysis:
        analysis = ProjectAnalysis(name=self.path.name)

        self._scan_directory_tree(analysis)
        self._detect_project_type(analysis)

        if analysis.project_type == "node":
            self._scan_node(analysis)
        elif analysis.project_type == "python":
            self._scan_python(analysis)
        elif analysis.project_type == "go":
            self._scan_go(analysis)
        elif analysis.project_type == "java":
            self._scan_java(analysis)

        self._detect_entry_points(analysis)
        self._detect_config_files(analysis)
        self._detect_api_routes(analysis)
        self._detect_data_models(analysis)
        self._detect_test_frameworks(analysis)

        return analysis

    # -- directory tree -----------------------------------------------------

    def _scan_directory_tree(self, analysis: ProjectAnalysis) -> None:
        lines: list[str] = [f"{self.path.name}/"]
        self._build_tree(self.path, lines, prefix="", depth=0)
        analysis.directory_tree = "\n".join(lines)

    def _build_tree(self, directory: Path, lines: list[str], prefix: str, depth: int) -> None:
        if depth >= self.max_depth:
            return
        try:
            entries = sorted(directory.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
        except PermissionError:
            return

        visible = [e for e in entries if not _should_skip_dir(e.name) and not e.name.endswith((".pyc",))]
        # Limit to first 30 entries per level to keep output manageable
        visible = visible[:30]

        for i, entry in enumerate(visible):
            is_last = i == len(visible) - 1
            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{entry.name}")
            if entry.is_dir() and not _should_skip_dir(entry.name):
                extension = "    " if is_last else "│   "
                self._build_tree(entry, lines, prefix + extension, depth + 1)

    # -- project type detection --------------------------------------------

    _TYPE_MARKERS: dict[str, list[str]] = {
        "node": ["package.json"],
        "python": ["requirements.txt", "pyproject.toml", "setup.py", "Pipfile"],
        "go": ["go.mod"],
        "java": ["pom.xml", "build.gradle", "build.gradle.kts"],
    }

    def _detect_project_type(self, analysis: ProjectAnalysis) -> None:
        for ptype, markers in self._TYPE_MARKERS.items():
            for marker in markers:
                if (self.path / marker).exists():
                    analysis.project_type = ptype
                    return

    # -- node.js scanning --------------------------------------------------

    def _scan_node(self, analysis: ProjectAnalysis) -> None:
        pkg = self._read_json(self.path / "package.json")
        if not pkg:
            return

        analysis.raw_data["package_json"] = pkg

        # Languages
        tsconfig = (self.path / "tsconfig.json").exists()
        if tsconfig:
            analysis.languages.append("TypeScript")
        analysis.languages.append("JavaScript")

        # Frameworks
        all_deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        dep_names = set(all_deps.keys())

        framework_map = {
            "next": "Next.js",
            "nuxt": "Nuxt",
            "react": "React",
            "vue": "Vue",
            "@nestjs/core": "NestJS",
            "express": "Express",
            "fastify": "Fastify",
            "svelte": "Svelte",
            "angular": "Angular",
            "@angular/core": "Angular",
            "hono": "Hono",
            "koa": "Koa",
        }
        for dep_key, fw_name in framework_map.items():
            if dep_key in dep_names:
                ver = all_deps[dep_key].lstrip("^~>=<")
                analysis.frameworks.append(f"{fw_name} {ver}")

        # Dependencies
        for name, ver in pkg.get("dependencies", {}).items():
            analysis.dependencies.append(
                Dependency(name=name, version=ver.lstrip("^~>=<"), dev=False, category="core")
            )
        for name, ver in pkg.get("devDependencies", {}).items():
            analysis.dependencies.append(
                Dependency(name=name, version=ver.lstrip("^~>=<"), dev=True, category="dev")
            )

        # Scripts
        analysis.scripts = pkg.get("scripts", {})

        # Build tools
        build_markers = {
            "vite": "Vite", "webpack": "Webpack", "esbuild": "esbuild",
            "rollup": "Rollup", "turbo": "Turborepo", "@rspack/core": "Rspack",
        }
        for marker, tool in build_markers.items():
            if marker in dep_names:
                analysis.build_tools.append(tool)

        # Test frameworks
        test_markers = {
            "jest": "Jest", "vitest": "Vitest", "mocha": "Mocha",
            "cypress": "Cypress", "@playwright/test": "Playwright",
            "@testing-library/react": "React Testing Library",
        }
        for marker, tf in test_markers.items():
            if marker in dep_names:
                analysis.test_frameworks.append(tf)

        # Data layer
        data_markers = {
            "prisma": "Prisma", "@prisma/client": "Prisma",
            "mongoose": "Mongoose", "typeorm": "TypeORM",
            "@sequelize/core": "Sequelize", "drizzle-orm": "Drizzle",
            "pg": "PostgreSQL (pg)", "mysql2": "MySQL2",
            "better-sqlite3": "SQLite (better-sqlite3)",
        }
        for marker, dl in data_markers.items():
            if marker in dep_names:
                analysis.data_models.append(f"ORM/DB: {dl}")

    # -- python scanning ---------------------------------------------------

    def _scan_python(self, analysis: ProjectAnalysis) -> None:
        analysis.languages.append("Python")

        # Try pyproject.toml first
        pyproject = self._read_toml_deps(self.path / "pyproject.toml")
        if pyproject:
            analysis.raw_data["pyproject"] = pyproject
            for dep in pyproject.get("deps", []):
                name, ver = self._split_python_dep(dep)
                analysis.dependencies.append(
                    Dependency(name=name, version=ver, dev=False, category="core")
                )
            for dep in pyproject.get("dev_deps", []):
                name, ver = self._split_python_dep(dep)
                analysis.dependencies.append(
                    Dependency(name=name, version=ver, dev=True, category="dev")
                )
            # Framework detection from deps
            all_dep_names = [self._split_python_dep(d)[0].lower() for d in pyproject.get("deps", [])]
            self._detect_python_frameworks(all_dep_names, analysis)

        # Try requirements.txt
        req_file = self.path / "requirements.txt"
        if req_file.exists():
            for line in req_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    name, ver = self._split_python_dep(line)
                    if not any(d.name == name for d in analysis.dependencies):
                        analysis.dependencies.append(
                            Dependency(name=name, version=ver, dev=False, category="core")
                        )

    def _detect_python_frameworks(self, dep_names: list[str], analysis: ProjectAnalysis) -> None:
        fw_map = {
            "django": "Django", "fastapi": "FastAPI", "flask": "Flask",
            "starlette": "Starlette", "sanic": "Sanic", "aiohttp": "AIOHTTP",
            "tornado": "Tornado", "pyramid": "Pyramid",
            "sqlalchemy": "SQLAlchemy", "alembic": "Alembic",
            "pytest": "pytest", "black": "Black", "ruff": "Ruff",
        }
        for dep, fw in fw_map.items():
            if dep in dep_names:
                if dep in ("pytest", "black", "ruff"):
                    analysis.test_frameworks.append(fw) if dep == "pytest" else analysis.build_tools.append(fw)
                elif dep in ("sqlalchemy", "alembic"):
                    analysis.data_models.append(f"ORM: {fw}")
                else:
                    analysis.frameworks.append(fw)

    @staticmethod
    def _split_python_dep(dep_str: str) -> tuple[str, str]:
        for op in (">=", "<=", "!=", "~=", "==", ">=", ">", "<", "="):
            if op in dep_str:
                name, _, ver = dep_str.partition(op)
                return name.strip(), ver.strip()
        return dep_str.strip(), ""

    # -- go scanning -------------------------------------------------------

    def _scan_go(self, analysis: ProjectAnalysis) -> None:
        analysis.languages.append("Go")
        go_mod = self.path / "go.mod"
        if go_mod.exists():
            content = go_mod.read_text(encoding="utf-8")
            # Module name
            m = re.search(r"^module\s+(\S+)", content, re.MULTILINE)
            if m:
                analysis.raw_data["go_module"] = m.group(1)
            # Dependencies
            in_require = False
            for line in content.splitlines():
                line = line.strip()
                if line.startswith("require ("):
                    in_require = True
                    continue
                if line == ")":
                    in_require = False
                    continue
                if in_require and line and not line.startswith("//"):
                    parts = line.split()
                    if len(parts) >= 2:
                        analysis.dependencies.append(
                            Dependency(name=parts[0], version=parts[1].lstrip("v"), dev=False, category="core")
                        )

    # -- java scanning -----------------------------------------------------

    def _scan_java(self, analysis: ProjectAnalysis) -> None:
        analysis.languages.append("Java")
        pom = self.path / "pom.xml"
        if pom.exists():
            content = pom.read_text(encoding="utf-8")
            deps = re.findall(
                r"<groupId>([^<]+)</groupId>\s*<artifactId>([^<]+)</artifactId>(?:\s*<version>([^<]+)</version>)?",
                content,
            )
            for group, artifact, ver in deps:
                name = f"{group}:{artifact}"
                analysis.dependencies.append(
                    Dependency(name=name, version=ver or "", dev=False, category="core")
                )

    # -- entry points ------------------------------------------------------

    def _detect_entry_points(self, analysis: ProjectAnalysis) -> None:
        entry_markers = [
            "main.ts", "main.js", "main.py", "main.go", "main.java",
            "index.ts", "index.js", "app.ts", "app.js", "app.py",
            "src/main.ts", "src/main.js", "src/index.ts", "src/index.js",
            "src/app.ts", "src/app.tsx", "src/main.py",
            "cmd/main.go",
        ]
        for marker in entry_markers:
            if (self.path / marker).exists():
                analysis.entry_points.append(marker)

    # -- config files ------------------------------------------------------

    def _detect_config_files(self, analysis: ProjectAnalysis) -> None:
        config_markers = [
            "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
            ".env.example", ".env.local.example",
            ".github/workflows", ".gitlab-ci.yml", "Jenkinsfile",
            "vercel.json", "netlify.toml",
            "nginx.conf",
            "Makefile", "justfile",
        ]
        for marker in config_markers:
            p = self.path / marker
            if p.exists():
                analysis.config_files.append(marker)

    # -- API routes --------------------------------------------------------

    def _detect_api_routes(self, analysis: ProjectAnalysis) -> None:
        # Next.js API routes: app/api/ or pages/api/
        for api_dir in ["app/api", "pages/api", "src/app/api", "src/pages/api"]:
            api_path = self.path / api_dir
            if api_path.is_dir():
                for ext in ("ts", "js"):
                    for route_file in sorted(api_path.rglob(f"route.{ext}")):
                        rel = route_file.relative_to(self.path)
                        # Convert file path to API route
                        route = str(rel.parent).replace("app/", "/").replace("pages/", "/")
                        route = re.sub(r"\[([^\]]+)\]", r"{\1}", route)
                        if not route.startswith("/"):
                            route = "/" + route
                        analysis.api_routes.append(route)

        # NestJS / Express controllers
        for pattern in ["**/*.controller.ts", "**/*.controller.js"]:
            for f in sorted(self.path.rglob(pattern))[:20]:
                rel = f.relative_to(self.path)
                analysis.api_routes.append(f"controller: {rel}")

        # FastAPI / Flask routes in Python
        for py_file in sorted(self.path.rglob("*.py"))[:50]:
            try:
                content = py_file.read_text(encoding="utf-8")
            except Exception:
                continue
            routes = re.findall(
                r'@(?:app|router)\.(?:get|post|put|delete|patch)\(["\x27]([^"\\x27]+)["\x27]',
                content,
            )
            for route in routes:
                rel = py_file.relative_to(self.path)
                analysis.api_routes.append(f"{route} ({rel})")

    # -- data models -------------------------------------------------------

    def _detect_data_models(self, analysis: ProjectAnalysis) -> None:
        # Prisma schema
        prisma = self.path / "prisma" / "schema.prisma"
        if prisma.exists():
            content = prisma.read_text(encoding="utf-8")
            models = re.findall(r"^model\s+(\w+)\s*\{", content, re.MULTILINE)
            for m in models:
                # Extract fields
                model_block = re.search(
                    rf"model {m}\s*\{{([^}}]+)}}", content, re.MULTILINE | re.DOTALL
                )
                fields = []
                if model_block:
                    for line in model_block.group(1).splitlines():
                        line = line.strip()
                        if line and not line.startswith("//") and not line.startswith("@@"):
                            parts = line.split()
                            if len(parts) >= 2:
                                fields.append(f"{parts[0]}: {parts[1]}")
                analysis.data_models.append(f"{m} (prisma): {', '.join(fields[:8])}")

        # SQLAlchemy / Django models
        for py_file in sorted(self.path.rglob("*.py"))[:50]:
            try:
                content = py_file.read_text(encoding="utf-8")
            except Exception:
                continue
            rel = str(py_file.relative_to(self.path))
            # SQLAlchemy
            if "Base" in content or "declarative_base" in content:
                models = re.findall(r"class\s+(\w+)\(.*Base.*\)", content)
                for m in models:
                    if not any(m in dm for dm in analysis.data_models):
                        analysis.data_models.append(f"{m} ({rel})")
            # Django
            if "models.Model" in content:
                models = re.findall(r"class\s+(\w+)\(models\.Model\)", content)
                for m in models:
                    if not any(m in dm for dm in analysis.data_models):
                        analysis.data_models.append(f"{m} ({rel})")

    # -- test frameworks ---------------------------------------------------

    def _detect_test_frameworks(self, analysis: ProjectAnalysis) -> None:
        if analysis.test_frameworks:
            return  # Already detected via dependency scan

        # Check for test config files
        test_markers = {
            "jest.config.js": "Jest", "jest.config.ts": "Jest",
            "vitest.config.ts": "Vitest", "vitest.config.js": "Vitest",
            "pytest.ini": "pytest", "setup.cfg": "pytest",
            "conftest.py": "pytest",
            "cypress.config.ts": "Cypress", "playwright.config.ts": "Playwright",
        }
        for marker, tf in test_markers.items():
            if (self.path / marker).exists() and tf not in analysis.test_frameworks:
                analysis.test_frameworks.append(tf)

    # -- helpers -----------------------------------------------------------

    def _read_json(self, path: Path) -> dict | None:
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None

    def _read_toml_deps(self, path: Path) -> dict | None:
        if not path.exists():
            return None
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return None

        result: dict = {"deps": [], "dev_deps": []}

        # Minimal TOML parsing for dependencies only
        # [project] dependencies
        in_project = False
        in_deps = False
        in_dev_deps = False

        for line in content.splitlines():
            stripped = line.strip()

            if stripped == "[project]":
                in_project = True
                in_deps = False
                in_dev_deps = False
                continue
            elif stripped == "[project.optional-dependencies]":
                in_project = False
                in_deps = False
                in_dev_deps = True
                continue
            elif stripped.startswith("["):
                in_project = False
                in_deps = False
                in_dev_deps = False
                continue

            if in_project and stripped.startswith("dependencies"):
                in_deps = True
                continue

            if in_deps and stripped.startswith('"'):
                dep = stripped.strip('",')
                result["deps"].append(dep)
            elif in_dev_deps and stripped.startswith('"'):
                dep = stripped.strip('",')
                result["dev_deps"].append(dep)
            elif in_deps and stripped == "]":
                in_deps = False
            elif in_dev_deps and stripped == "]":
                in_dev_deps = False

        return result if result["deps"] or result["dev_deps"] else None


# ---------------------------------------------------------------------------
# Output generation
# ---------------------------------------------------------------------------

def generate_analysis_markdown(analysis: ProjectAnalysis) -> str:
    """Convert a ProjectAnalysis to a structured markdown source document."""
    lines: list[str] = [
        f"# Codebase Analysis: {analysis.name}",
        "",
        f"> Auto-generated by `harness wiki extract` on {date.today().isoformat()}",
        "",
        "## Project Overview",
        f"- **Name**: {analysis.name}",
        f"- **Type**: {analysis.project_type}",
    ]

    if analysis.languages:
        lines.append(f"- **Languages**: {', '.join(analysis.languages)}")
    if analysis.frameworks:
        lines.append(f"- **Frameworks**: {', '.join(analysis.frameworks)}")

    lines.append("")

    # Directory tree
    if analysis.directory_tree:
        lines += [
            "## Directory Structure",
            "```",
            analysis.directory_tree,
            "```",
            "",
        ]

    # Dependencies
    core_deps = [d for d in analysis.dependencies if not d.dev]
    dev_deps = [d for d in analysis.dependencies if d.dev]

    if core_deps:
        lines += [
            "## Core Dependencies",
            "",
            "| Package | Version |",
            "|---------|---------|",
        ]
        for d in core_deps[:30]:
            lines.append(f"| {d.name} | {d.version or '—'} |")
        lines.append("")

    if dev_deps:
        lines += [
            "## Dev Dependencies",
            "",
            "| Package | Version |",
            "|---------|---------|",
        ]
        for d in dev_deps[:20]:
            lines.append(f"| {d.name} | {d.version or '—'} |")
        lines.append("")

    # Architecture (from frameworks + data models)
    arch_items = []
    if analysis.frameworks:
        arch_items.append(f"- Framework: {', '.join(analysis.frameworks)}")
    if analysis.build_tools:
        arch_items.append(f"- Build: {', '.join(analysis.build_tools)}")
    if analysis.data_models:
        orm_items = [dm for dm in analysis.data_models if dm.startswith("ORM")]
        if orm_items:
            arch_items.append(f"- Data: {', '.join(orm_items)}")

    if arch_items:
        lines += ["## Architecture", ""] + arch_items + [""]

    # Scripts
    if analysis.scripts:
        lines += [
            "## Scripts",
            "",
            "| Script | Command |",
            "|--------|---------|",
        ]
        for name, cmd in list(analysis.scripts.items())[:15]:
            lines.append(f"| {name} | `{cmd}` |")
        lines.append("")

    # Entry points
    if analysis.entry_points:
        lines += ["## Entry Points", ""]
        for ep in analysis.entry_points:
            lines.append(f"- `{ep}`")
        lines.append("")

    # API routes
    if analysis.api_routes:
        lines += ["## API Endpoints", ""]
        for route in analysis.api_routes[:30]:
            lines.append(f"- {route}")
        lines.append("")

    # Data models
    model_entries = [dm for dm in analysis.data_models if not dm.startswith("ORM")]
    if model_entries:
        lines += ["## Data Models", ""]
        for dm in model_entries[:20]:
            lines.append(f"- {dm}")
        lines.append("")

    # Config files
    if analysis.config_files:
        lines += ["## Configuration", ""]
        for cf in analysis.config_files:
            lines.append(f"- {cf}")
        lines.append("")

    # Test setup
    if analysis.test_frameworks:
        lines += ["## Test Setup", ""]
        for tf in analysis.test_frameworks:
            lines.append(f"- Framework: {tf}")
        lines.append("")

    return "\n".join(lines)


def generate_analysis_json(analysis: ProjectAnalysis) -> dict:
    """Convert a ProjectAnalysis to a JSON-serializable dict."""
    return {
        "name": analysis.name,
        "project_type": analysis.project_type,
        "frameworks": analysis.frameworks,
        "languages": analysis.languages,
        "dependencies": [
            {"name": d.name, "version": d.version, "dev": d.dev, "category": d.category}
            for d in analysis.dependencies
        ],
        "entry_points": analysis.entry_points,
        "api_routes": analysis.api_routes,
        "data_models": analysis.data_models,
        "config_files": analysis.config_files,
        "test_frameworks": analysis.test_frameworks,
        "build_tools": analysis.build_tools,
        "scripts": analysis.scripts,
    }
