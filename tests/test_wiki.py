"""Tests for harness.wiki — page, index, log, lint, sync modules."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from harness.wiki.index import (
    IndexEntry,
    add_entry,
    parse_index,
    rebuild_index,
    update_entry,
    write_index,
)
from harness.wiki.lint import LintIssue, auto_fix, run_lint
from harness.wiki.log import append_log, last_operation_date, rotate_log
from harness.wiki.page import (
    PageFrontmatter,
    create_page,
    parse_page,
    update_frontmatter,
    write_page,
)
from harness.wiki.sync import (
    FileChange,
    classify_change,
    match_pages_to_changes,
    pull_relevant_pages,
)


# ============================================================================
# page.py tests
# ============================================================================

class TestPageFrontmatter:
    def test_today_format(self):
        result = PageFrontmatter.today()
        assert len(result) == 10  # YYYY-MM-DD
        assert result[4] == "-"


class TestParsePage:
    def test_parse_valid_frontmatter(self, tmp_path: Path):
        page = tmp_path / "test.md"
        page.write_text(
            '---\n'
            'title: "Test Page"\n'
            'description: "A test"\n'
            'type: entity\n'
            'tags: [python, testing]\n'
            'sources: [src/main.py]\n'
            'created: 2024-01-01\n'
            'updated: 2024-06-15\n'
            'related: [other.md]\n'
            '---\n'
            '\n'
            '# Test Page\n'
            '\n'
            'Body content.\n'
        )
        fm, body = parse_page(page)
        assert fm.title == "Test Page"
        assert fm.description == "A test"
        assert fm.type == "entity"
        assert fm.tags == ["python", "testing"]
        assert fm.sources == ["src/main.py"]
        assert fm.created == "2024-01-01"
        assert fm.updated == "2024-06-15"
        assert fm.related == ["other.md"]
        assert "Body content." in body

    def test_parse_no_frontmatter(self, tmp_path: Path):
        page = tmp_path / "bare.md"
        page.write_text("# Bare Page\n\nNo frontmatter.\n")
        fm, body = parse_page(page)
        assert fm.title == ""
        assert fm.type == "concept"
        assert "# Bare Page" in body

    def test_parse_empty_frontmatter(self, tmp_path: Path):
        page = tmp_path / "empty_fm.md"
        page.write_text("---\n---\n\nContent.\n")
        fm, body = parse_page(page)
        assert fm.title == ""
        assert "Content." in body


class TestWritePage:
    def test_roundtrip(self, tmp_path: Path):
        page = tmp_path / "rt.md"
        fm = PageFrontmatter(
            title="RT", description="roundtrip", type="concept",
            tags=["a"], sources=["b.py"], created="2024-01-01", updated="2024-01-02",
        )
        write_page(page, fm, "Body text.")
        fm2, body2 = parse_page(page)
        assert fm2.title == "RT"
        assert fm2.tags == ["a"]
        assert "Body text." in body2

    def test_atomic_write(self, tmp_path: Path):
        page = tmp_path / "atomic.md"
        fm = PageFrontmatter(title="Atomic", description="", type="entity")
        write_page(page, fm, "Content")
        assert page.exists()
        assert not (tmp_path / "atomic.md.tmp").exists()


class TestUpdateFrontmatter:
    def test_update_field(self, tmp_path: Path):
        page = tmp_path / "upd.md"
        fm = PageFrontmatter(title="Old", description="", type="concept")
        write_page(page, fm, "Body")
        update_frontmatter(page, title="New", tags=["x", "y"])
        fm2, body2 = parse_page(page)
        assert fm2.title == "New"
        assert fm2.tags == ["x", "y"]
        assert "Body" in body2


class TestCreatePage:
    def test_creates_file(self, tmp_path: Path):
        pages_dir = tmp_path / "pages"
        pages_dir.mkdir()
        fm = PageFrontmatter(title="New Page", description="desc", type="entity")
        path = create_page(pages_dir, "new-page", fm, "Content here")
        assert path.name == "new-page.md"
        assert path.exists()
        fm2, body2 = parse_page(path)
        assert fm2.title == "New Page"
        assert "Content here" in body2

    def test_auto_extends_md(self, tmp_path: Path):
        pages_dir = tmp_path / "pages"
        pages_dir.mkdir()
        fm = PageFrontmatter(title="X", description="", type="concept")
        path = create_page(pages_dir, "test.txt", fm)
        assert path.name == "test.txt.md"


# ============================================================================
# index.py tests
# ============================================================================

class TestParseIndex:
    def test_parse_empty(self, tmp_path: Path):
        index_path = tmp_path / "index.md"
        entries, stats = parse_index(index_path)
        assert entries == []
        assert stats["total_pages"] == 0

    def test_parse_valid_index(self, tmp_path: Path):
        index_path = tmp_path / "index.md"
        index_path.write_text(
            "# Wiki Index\n\n"
            "| Page | Title | Type | Tags | Sources | Updated |\n"
            "|------|-------|------|------|---------|--------|\n"
            "| [foo.md](pages/foo.md) | Foo | entity | python, test | src/foo.py | 2024-01-01 |\n"
            "| [bar.md](pages/bar.md) | Bar | concept | — | — | 2024-02-01 |\n"
            "\n## Statistics\n\n- Total pages: 2\n- Entity pages: 1\n- Concept pages: 1\n"
        )
        entries, stats = parse_index(index_path)
        assert len(entries) == 2
        assert entries[0].filename == "foo.md"
        assert entries[0].title == "Foo"
        assert entries[0].type == "entity"
        assert entries[0].tags == ["python", "test"]
        assert entries[1].tags == []
        assert stats["total_pages"] == 2


class TestWriteIndex:
    def test_roundtrip(self, tmp_path: Path):
        index_path = tmp_path / "index.md"
        entries = [
            IndexEntry(filename="a.md", title="A", type="entity", tags=["x"], sources=["s.py"], updated="2024-01-01"),
            IndexEntry(filename="b.md", title="B", type="concept", updated="2024-02-01"),
        ]
        write_index(index_path, entries)
        entries2, stats = parse_index(index_path)
        assert len(entries2) == 2
        assert entries2[0].filename == "a.md"
        assert stats["total_pages"] == 2
        assert stats["entity_pages"] == 1


class TestAddEntry:
    def test_add_new(self, tmp_path: Path):
        index_path = tmp_path / "index.md"
        write_index(index_path, [])
        entry = IndexEntry(filename="new.md", title="New", type="entity")
        add_entry(index_path, entry)
        entries, _ = parse_index(index_path)
        assert len(entries) == 1
        assert entries[0].filename == "new.md"

    def test_skip_duplicate(self, tmp_path: Path):
        index_path = tmp_path / "index.md"
        entry = IndexEntry(filename="dup.md", title="Dup", type="concept")
        add_entry(index_path, entry)
        add_entry(index_path, entry)
        entries, _ = parse_index(index_path)
        assert len(entries) == 1


class TestUpdateEntry:
    def test_update_title(self, tmp_path: Path):
        index_path = tmp_path / "index.md"
        write_index(index_path, [IndexEntry(filename="x.md", title="Old", type="entity")])
        update_entry(index_path, "x.md", title="New Title")
        entries, _ = parse_index(index_path)
        assert entries[0].title == "New Title"


class TestRebuildIndex:
    def test_rebuild_from_pages(self, tmp_path: Path):
        pages_dir = tmp_path / "pages"
        pages_dir.mkdir()
        fm = PageFrontmatter(title="Page1", description="", type="entity", tags=["t"], sources=["s.py"])
        write_page(pages_dir / "page1.md", fm, "Body")

        index_path = tmp_path / "index.md"
        count = rebuild_index(pages_dir, index_path)
        assert count == 1
        entries, _ = parse_index(index_path)
        assert entries[0].filename == "page1.md"
        assert entries[0].title == "Page1"

    def test_rebuild_empty_dir(self, tmp_path: Path):
        pages_dir = tmp_path / "pages"
        pages_dir.mkdir()
        index_path = tmp_path / "index.md"
        count = rebuild_index(pages_dir, index_path)
        assert count == 0


# ============================================================================
# log.py tests
# ============================================================================

class TestAppendLog:
    def test_creates_new_log(self, tmp_path: Path):
        log_path = tmp_path / "log.md"
        append_log(log_path, "ingest", pages=["a.md"], sources=["src/a.py"], summary="Added a.md")
        text = log_path.read_text()
        assert "## [ingest]" in text
        assert "a.md" in text
        assert "src/a.py" in text

    def test_appends_to_existing(self, tmp_path: Path):
        log_path = tmp_path / "log.md"
        append_log(log_path, "ingest", pages=["a.md"], sources=[], summary="First")
        append_log(log_path, "lint", pages=[], sources=[], summary="Second")
        text = log_path.read_text()
        assert text.count("## [") == 2

    def test_extra_fields(self, tmp_path: Path):
        log_path = tmp_path / "log.md"
        append_log(log_path, "sync", pages=[], sources=[], summary="S", commit="abc1234")
        text = log_path.read_text()
        assert "abc1234" in text


class TestRotateLog:
    def test_no_rotation_needed(self, tmp_path: Path):
        log_path = tmp_path / "log.md"
        append_log(log_path, "op", pages=[], sources=[], summary="S")
        result = rotate_log(log_path, max_entries=200)
        assert result is False

    def test_rotation_trims(self, tmp_path: Path):
        log_path = tmp_path / "log.md"
        for i in range(10):
            append_log(log_path, "op", pages=[], sources=[], summary=f"Entry {i}")
        result = rotate_log(log_path, max_entries=5)
        assert result is True
        text = log_path.read_text()
        assert text.count("## [op]") == 5

    def test_no_rotation_missing_file(self, tmp_path: Path):
        result = rotate_log(tmp_path / "missing.md")
        assert result is False


class TestLastOperationDate:
    def test_finds_date(self, tmp_path: Path):
        log_path = tmp_path / "log.md"
        append_log(log_path, "ingest", pages=[], sources=[], summary="S")
        date = last_operation_date(log_path, "ingest")
        assert date is not None
        assert len(date) == 10  # YYYY-MM-DD

    def test_no_match(self, tmp_path: Path):
        log_path = tmp_path / "log.md"
        append_log(log_path, "ingest", pages=[], sources=[], summary="S")
        date = last_operation_date(log_path, "sync")
        assert date is None


# ============================================================================
# lint.py tests
# ============================================================================

class TestRunLint:
    def test_all_pass_empty_wiki(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "pages").mkdir()
        write_index(wiki_dir / "index.md", [])
        issues = run_lint(wiki_dir)
        assert len(issues) == 9
        assert all(i.severity == "pass" for i in issues)

    def test_missing_index(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "pages").mkdir()
        (wiki_dir / "pages" / "a.md").write_text("# A\n")
        issues = run_lint(wiki_dir)
        assert issues[0].severity == "error"  # index integrity
        assert issues[1].severity == "warn"  # orphan pages

    def test_phantom_entries(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "pages").mkdir()
        entries = [IndexEntry(filename="ghost.md", title="Ghost", type="concept")]
        write_index(wiki_dir / "index.md", entries)
        issues = run_lint(wiki_dir)
        assert issues[2].severity == "warn"  # phantom entries

    def test_tag_consistency_detects_variants(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "pages").mkdir()
        entries = [
            IndexEntry(filename="a.md", title="A", type="concept", tags=["Python"]),
            IndexEntry(filename="b.md", title="B", type="concept", tags=["python"]),
        ]
        write_index(wiki_dir / "index.md", entries)
        issues = run_lint(wiki_dir)
        assert issues[6].severity == "info"  # tag consistency

    def test_unsourced_pages(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "pages").mkdir()
        entries = [
            IndexEntry(filename="a.md", title="A", type="entity", sources=[]),
        ]
        write_index(wiki_dir / "index.md", entries)
        issues = run_lint(wiki_dir)
        assert issues[7].severity == "info"  # unsourced pages

    def test_log_staleness_missing(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "pages").mkdir()
        fm = PageFrontmatter(title="P", description="", type="concept")
        write_page(wiki_dir / "pages" / "p.md", fm, "body")
        rebuild_index(wiki_dir / "pages", wiki_dir / "index.md")
        issues = run_lint(wiki_dir)
        assert issues[8].severity == "warn"  # log missing but pages exist


class TestAutoFix:
    def test_fix_orphan_pages(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        pages_dir = wiki_dir / "pages"
        pages_dir.mkdir()
        fm = PageFrontmatter(title="Orphan", description="", type="entity", tags=["t"])
        write_page(pages_dir / "orphan.md", fm, "Body")
        # index is empty — orphan
        write_index(wiki_dir / "index.md", [])

        issues = run_lint(wiki_dir)
        orphan_issue = issues[1]
        fixes = auto_fix(wiki_dir, [orphan_issue])
        assert len(fixes) == 1
        entries, _ = parse_index(wiki_dir / "index.md")
        assert any(e.filename == "orphan.md" for e in entries)

    def test_fix_phantom_entries(self, tmp_path: Path):
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        pages_dir = wiki_dir / "pages"
        pages_dir.mkdir()
        # Create the real page file so it's not phantom
        fm = PageFrontmatter(title="Real", description="", type="concept")
        write_page(pages_dir / "real.md", fm, "Body")
        entries = [
            IndexEntry(filename="real.md", title="Real", type="concept"),
            IndexEntry(filename="phantom.md", title="Phantom", type="concept"),
        ]
        write_index(wiki_dir / "index.md", entries)

        issues = run_lint(wiki_dir)
        phantom_issue = issues[2]
        fixes = auto_fix(wiki_dir, [phantom_issue])
        assert len(fixes) == 1
        entries2, _ = parse_index(wiki_dir / "index.md")
        filenames = {e.filename for e in entries2}
        assert "phantom.md" not in filenames
        assert "real.md" in filenames


# ============================================================================
# sync.py tests
# ============================================================================

class TestClassifyChange:
    def test_architecture_patterns(self):
        assert classify_change("src/__init__.py", {}) == "ARCHITECTURE"
        assert classify_change("lib/types.py", {}) == "ARCHITECTURE"
        assert classify_change("app/models.py", {}) == "ARCHITECTURE"

    def test_behavior_patterns(self):
        assert classify_change("tests/test_foo.py", {}) == "BEHAVIOR"
        assert classify_change("src/cli.py", {}) == "BEHAVIOR"
        assert classify_change("app/api/routes.py", {}) == "BEHAVIOR"

    def test_minor_default(self):
        assert classify_change("src/utils.py", {}) == "MINOR"
        assert classify_change("README.md", {}) == "MINOR"

    def test_large_diff_is_behavior(self):
        assert classify_change("some/file.py", {"insertions": 30, "deletions": 25}) == "BEHAVIOR"

    def test_small_diff_is_minor(self):
        assert classify_change("some/file.py", {"insertions": 5, "deletions": 3}) == "MINOR"


class TestMatchPagesToChanges:
    def test_match_by_source(self):
        entries = [
            IndexEntry(filename="api.md", title="API Module", type="entity",
                       sources=["src/api/handlers.py"], tags=[]),
        ]
        changes = [
            FileChange(path="src/api/handlers.py", category="BEHAVIOR", status="modified"),
        ]
        result = match_pages_to_changes(entries, changes)
        assert "api.md" in result
        assert "src/api/handlers.py" in result["api.md"]

    def test_match_by_title_keyword(self):
        entries = [
            IndexEntry(filename="auth.md", title="Authentication", type="entity",
                       sources=[], tags=["auth"]),
        ]
        changes = [
            FileChange(path="src/auth/login.py", category="BEHAVIOR", status="modified"),
        ]
        result = match_pages_to_changes(entries, changes)
        assert "auth.md" in result

    def test_no_match(self):
        entries = [
            IndexEntry(filename="x.md", title="X", type="concept", sources=[], tags=["unrelated"]),
        ]
        changes = [
            FileChange(path="src/y.py", category="MINOR", status="added"),
        ]
        result = match_pages_to_changes(entries, changes)
        assert result == {}


class TestPullRelevantPages:
    def test_match_by_keyword(self, tmp_path: Path):
        entries = [
            IndexEntry(filename="auth.md", title="Authentication Flow", type="entity",
                       tags=["security", "auth"]),
            IndexEntry(filename="db.md", title="Database Schema", type="entity",
                       tags=["database", "postgres"]),
        ]
        write_index(tmp_path / "index.md", entries)
        results = pull_relevant_pages(tmp_path / "index.md", ["auth", "security"])
        assert len(results) >= 1
        assert results[0]["filename"] == "auth.md"
        assert results[0]["score"] > 0

    def test_empty_index(self, tmp_path: Path):
        write_index(tmp_path / "index.md", [])
        results = pull_relevant_pages(tmp_path / "index.md", ["test"])
        assert results == []

    def test_top_n_limit(self, tmp_path: Path):
        entries = [
            IndexEntry(filename=f"page{i}.md", title=f"Page {i}", type="concept", tags=["test"])
            for i in range(10)
        ]
        write_index(tmp_path / "index.md", entries)
        results = pull_relevant_pages(tmp_path / "index.md", ["test"], top_n=3)
        assert len(results) == 3


# ============================================================================
# CLI integration tests
# ============================================================================

class TestWikiCLI:
    def test_init_creates_structure(self, tmp_path: Path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from harness.commands.wiki import handle_wiki
        import argparse

        args = argparse.Namespace(
            wiki_command="init",
            wiki_dir=str(tmp_path / "wiki"),
        )
        ret = handle_wiki(args)
        assert ret == 0
        assert (tmp_path / "wiki" / "pages").exists()
        assert (tmp_path / "wiki" / "sources").exists()
        assert (tmp_path / "wiki" / "index.md").exists()
        assert (tmp_path / "wiki" / "log.md").exists()

    def test_lint_on_initialized(self, tmp_path: Path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from harness.commands.wiki import handle_wiki
        import argparse

        args = argparse.Namespace(
            wiki_command="init",
            wiki_dir=str(tmp_path / "wiki"),
        )
        handle_wiki(args)

        args2 = argparse.Namespace(
            wiki_command="lint",
            fix=False,
            json=True,
            wiki_dir=str(tmp_path / "wiki"),
        )
        ret = handle_wiki(args2)
        assert ret == 0

    def test_status_json(self, tmp_path: Path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from harness.commands.wiki import handle_wiki
        import argparse

        args = argparse.Namespace(
            wiki_command="init",
            wiki_dir=str(tmp_path / "wiki"),
        )
        handle_wiki(args)

        args2 = argparse.Namespace(
            wiki_command="status",
            json=True,
            wiki_dir=str(tmp_path / "wiki"),
        )
        ret = handle_wiki(args2)
        assert ret == 0


class TestPrdSource:
    def test_generates_source_file(self, tmp_path: Path):
        """harness wiki prd-source generates a summary file in wiki/sources/."""
        from harness.commands.wiki import _handle_prd_source
        import argparse

        # Setup wiki directory
        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "pages").mkdir()
        (wiki_dir / "sources").mkdir()

        # Create a PRD JSON file
        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({
            "title": "Test Project Phase 1",
            "overview": "Build the foundation",
            "userStories": [
                {"id": "US-001", "title": "Setup", "priority": "P0", "acceptanceCriteria": ["Create project scaffold"]},
                {"id": "US-002", "title": "Schema", "priority": "P1", "acceptanceCriteria": ["Implement database schema"]},
            ],
        }))

        args = argparse.Namespace(
            prd_file=str(prd_path),
            project="test-project",
            phase=1,
            mode="multi",
            workspace=str(tmp_path),
        )
        ret = _handle_prd_source(args, wiki_dir)
        assert ret == 0

        source_file = wiki_dir / "sources" / "test-project-phase-1-prd-summary.md"
        assert source_file.exists()
        content = source_file.read_text()
        assert "US-001" in content
        assert "Setup" in content
        assert "Build the foundation" in content

    def test_idempotent_skip(self, tmp_path: Path):
        """Second run skips if source file already exists."""
        from harness.commands.wiki import _handle_prd_source
        import argparse

        wiki_dir = tmp_path / "wiki"
        wiki_dir.mkdir()
        (wiki_dir / "sources").mkdir()

        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({"title": "T", "userStories": [{"id": "US-001", "title": "X"}]}))

        # Pre-create the source file
        (wiki_dir / "sources" / "test-project-phase-1-prd-summary.md").write_text("# Existing content\n\nWith enough data\n")

        args = argparse.Namespace(
            prd_file=str(prd_path),
            project="test-project",
            phase=1,
            mode="multi",
            workspace=str(tmp_path),
        )
        ret = _handle_prd_source(args, wiki_dir)
        assert ret == 0  # Non-blocking skip

    def test_no_wiki_dir_graceful(self, tmp_path: Path):
        """Gracefully handles missing wiki directory."""
        from harness.commands.wiki import _handle_prd_source
        import argparse

        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({"title": "T", "userStories": []}))

        args = argparse.Namespace(
            prd_file=str(prd_path),
            project="test-project",
            phase=1,
            mode="multi",
            workspace=str(tmp_path / "nonexistent"),
        )
        ret = _handle_prd_source(args, tmp_path / "no-wiki")
        assert ret == 0  # Non-blocking
