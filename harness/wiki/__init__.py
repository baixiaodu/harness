"""Wiki engine — structural operations for the harness knowledge base."""

from harness.wiki.index import IndexEntry, parse_index, write_index, add_entry, update_entry, rebuild_index
from harness.wiki.page import PageFrontmatter, parse_page, write_page, update_frontmatter, create_page
from harness.wiki.log import append_log, rotate_log, last_operation_date
from harness.wiki.lint import LintIssue, run_lint, auto_fix
from harness.wiki.sync import FileChange, detect_changes, classify_change, match_pages_to_changes, pull_relevant_pages, get_current_commit

__all__ = [
    "IndexEntry", "parse_index", "write_index", "add_entry", "update_entry", "rebuild_index",
    "PageFrontmatter", "parse_page", "write_page", "update_frontmatter", "create_page",
    "append_log", "rotate_log", "last_operation_date",
    "LintIssue", "run_lint", "auto_fix",
    "FileChange", "detect_changes", "classify_change", "match_pages_to_changes", "pull_relevant_pages", "get_current_commit",
]
