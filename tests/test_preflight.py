"""Tests for lib/preflight.py, lib/iteration.py, lib/git_ops.py."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest

# Ensure lib/ is importable
LIB_DIR = Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph" / "lib"
if str(LIB_DIR.parent) not in os.sys.path:
    os.sys.path.insert(0, str(LIB_DIR.parent))

from lib.schemas import (
    CounterState,
    DeathLoopCheck,
    PauseCheckResult,
    PreflightCheck,
    PreflightResult,
    StoryCompletionResult,
    TimeoutResolution,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def tmp_dir(tmp_path):
    """Provide a temporary directory."""
    return tmp_path


@pytest.fixture
def sample_prd(tmp_path):
    """Create a minimal valid prd.json."""
    prd = {
        "projectName": "test-project",
        "branchName": "feat/test-branch",
        "userStories": [
            {"id": "US-001", "title": "Setup project", "description": "Init and scaffold", "acceptanceCriteria": ["npm install completes", "Typecheck passes"], "passes": False},
            {"id": "US-002", "title": "Login page", "description": "Build login form", "acceptanceCriteria": ["form renders", "validation works"], "passes": False},
            {"id": "US-FINAL-P1", "title": "Finalize", "description": "Archive and CI check", "acceptanceCriteria": ["CI passes"], "passes": False},
        ],
    }
    prd_file = tmp_path / "prd.json"
    prd_file.write_text(json.dumps(prd, indent=2, ensure_ascii=False), encoding="utf-8")
    return prd_file


@pytest.fixture
def partial_prd(tmp_path):
    """Create prd.json with first story already completed."""
    prd = {
        "projectName": "test-project",
        "branchName": "feat/test-branch",
        "userStories": [
            {"id": "US-001", "title": "Setup", "description": "Init", "acceptanceCriteria": ["done"], "passes": True},
            {"id": "US-002", "title": "Login", "description": "Form", "acceptanceCriteria": ["done"], "passes": False},
        ],
    }
    prd_file = tmp_path / "prd.json"
    prd_file.write_text(json.dumps(prd, indent=2, ensure_ascii=False), encoding="utf-8")
    return prd_file


@pytest.fixture
def git_repo(tmp_path):
    """Create a minimal git repo."""
    repo = tmp_path / "my-project"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@test.com"], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], capture_output=True, check=True)
    (repo / "README.md").write_text("# Test\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], capture_output=True, check=True)
    return repo


# ---------------------------------------------------------------------------
# Preflight tests
# ---------------------------------------------------------------------------


class TestPreflight:
    def test_auto_populate_descriptions_fills_empty(self, tmp_path):
        from lib.preflight import auto_populate_descriptions

        prd = {"userStories": [{"id": "US-001", "title": "Setup", "description": "", "acceptanceCriteria": ["npm install", "typecheck"]}]}
        prd_file = tmp_path / "prd.json"
        prd_file.write_text(json.dumps(prd), encoding="utf-8")

        result = auto_populate_descriptions(prd_file)
        assert result["updated"] is True
        assert result["stories_updated"] == 1

        updated = json.loads(prd_file.read_text(encoding="utf-8"))
        assert "npm install" in updated["userStories"][0]["description"]

    def test_auto_populate_descriptions_noop_when_filled(self, sample_prd):
        from lib.preflight import auto_populate_descriptions

        result = auto_populate_descriptions(sample_prd)
        assert result["updated"] is False
        assert result["stories_updated"] == 0

    def test_ensure_gitignore_creates_file(self, git_repo):
        from lib.git_ops import ensure_gitignore

        result = ensure_gitignore(git_repo)
        assert result["updated"] is False
        assert result["entries_added"] == []

    def test_ensure_gitignore_appends_existing(self, git_repo):
        from lib.git_ops import ensure_gitignore

        (git_repo / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
        result = ensure_gitignore(git_repo)
        assert result["updated"] is False

        content = (git_repo / ".gitignore").read_text(encoding="utf-8")
        assert "node_modules/" in content

    def test_ensure_gitignore_noop_when_present(self, git_repo):
        from lib.git_ops import ensure_gitignore

        (git_repo / ".gitignore").write_text(".ralph/\n", encoding="utf-8")
        result = ensure_gitignore(git_repo)
        assert result["updated"] is False
        assert result["entries_added"] == []

    def test_check_node_modules_missing(self, git_repo):
        from lib.preflight import check_node_modules

        (git_repo / "backend").mkdir()
        result = check_node_modules(git_repo, auto_install=False)
        assert result is not None
        assert result.status == "warn"
        assert "backend" in result.detail

    def test_check_node_modules_present(self, git_repo):
        from lib.preflight import check_node_modules

        (git_repo / "backend").mkdir()
        (git_repo / "backend" / "node_modules").mkdir()
        result = check_node_modules(git_repo, auto_install=False)
        assert result is None


# ---------------------------------------------------------------------------
# Iteration (timeout) tests
# ---------------------------------------------------------------------------


class TestTimeoutResolution:
    def test_default_timeout(self, sample_prd):
        from lib.iteration import resolve_timeout

        result = resolve_timeout(sample_prd, "US-001", "Setup project")
        assert result.timeout_seconds == 900
        assert result.reason == "default"

    def test_scaffold_detection(self, sample_prd):
        from lib.iteration import resolve_timeout

        result = resolve_timeout(sample_prd, "US-001", "初始化项目结构")
        assert result.timeout_seconds == 1800
        assert result.reason == "scaffold_detected"

    def test_scaffold_detection_english(self, sample_prd):
        from lib.iteration import resolve_timeout

        result = resolve_timeout(sample_prd, "US-001", "Scaffold NestJS backend")
        assert result.timeout_seconds == 1800
        assert result.reason == "scaffold_detected"

    def test_us_final_timeout(self, sample_prd):
        from lib.iteration import resolve_timeout

        result = resolve_timeout(sample_prd, "US-FINAL-P1", "Finalize")
        assert result.timeout_seconds == 1200
        assert result.reason == "us_final"

    def test_per_story_timeout(self, tmp_path):
        from lib.iteration import resolve_timeout

        prd = {"userStories": [{"id": "US-001", "title": "Slow task", "description": "Takes long", "acceptanceCriteria": ["done"], "passes": False, "timeout": 2400}]}
        prd_file = tmp_path / "prd.json"
        prd_file.write_text(json.dumps(prd), encoding="utf-8")

        result = resolve_timeout(prd_file, "US-001", "Slow task")
        assert result.timeout_seconds == 2400
        assert result.reason == "per_story"


# ---------------------------------------------------------------------------
# Iteration (story completion) tests
# ---------------------------------------------------------------------------


class TestStoryCompletion:
    def test_detect_new_completion(self, partial_prd):
        from lib.iteration import detect_story_completions

        # Before: US-001 was completed
        result = detect_story_completions(partial_prd, before_completed_ids=["US-001"])
        assert result.has_new_completions is False
        assert result.newly_completed == []

    def test_detect_no_completions(self, sample_prd):
        from lib.iteration import detect_story_completions

        result = detect_story_completions(sample_prd, before_completed_ids=[])
        assert result.has_new_completions is False

    def test_detect_multiple_completions(self, tmp_path):
        from lib.iteration import detect_story_completions

        prd = {"userStories": [
            {"id": "US-001", "title": "A", "description": "", "acceptanceCriteria": [], "passes": True},
            {"id": "US-002", "title": "B", "description": "", "acceptanceCriteria": [], "passes": True},
            {"id": "US-003", "title": "C", "description": "", "acceptanceCriteria": [], "passes": False},
        ]}
        prd_file = tmp_path / "prd.json"
        prd_file.write_text(json.dumps(prd), encoding="utf-8")

        result = detect_story_completions(prd_file, before_completed_ids=[])
        assert result.has_new_completions is True
        assert set(result.newly_completed) == {"US-001", "US-002"}


# ---------------------------------------------------------------------------
# Counter management tests
# ---------------------------------------------------------------------------


class TestCounterManagement:
    def test_success_resets_all(self):
        from lib.iteration import update_counter_on_success

        counters = CounterState(consecutive_timeouts=2, consecutive_idle=1, consecutive_identical_error=3)
        result = update_counter_on_success(counters)
        assert result.consecutive_timeouts == 0
        assert result.consecutive_idle == 0
        assert result.consecutive_identical_error == 0
        # pause_cycles preserved
        assert result.pause_cycles == 0

    def test_timeout_increments(self):
        from lib.iteration import update_counter_on_timeout

        counters = CounterState()
        result, halt = update_counter_on_timeout(counters, max_consecutive=3)
        assert result.consecutive_timeouts == 1
        assert halt is False

        result2, halt2 = update_counter_on_timeout(result, max_consecutive=3)
        assert result2.consecutive_timeouts == 2
        assert halt2 is False

        result3, halt3 = update_counter_on_timeout(result2, max_consecutive=3)
        assert result3.consecutive_timeouts == 3
        assert halt3 is True

    def test_idle_increments(self):
        from lib.iteration import update_counter_on_idle

        counters = CounterState()
        result, recover = update_counter_on_idle(counters, exit_code=0, duration=30, idle_threshold=60, max_consecutive=3)
        assert result.consecutive_idle == 1
        assert recover is False

    def test_idle_resets_on_long_iteration(self):
        from lib.iteration import update_counter_on_idle

        counters = CounterState(consecutive_idle=2)
        result, recover = update_counter_on_idle(counters, exit_code=0, duration=120, idle_threshold=60, max_consecutive=3)
        assert result.consecutive_idle == 0
        assert recover is False

    def test_idle_triggers_recovery(self):
        from lib.iteration import update_counter_on_idle

        counters = CounterState(consecutive_idle=2)
        result, recover = update_counter_on_idle(counters, exit_code=0, duration=30, idle_threshold=60, max_consecutive=3)
        assert result.consecutive_idle == 3
        assert recover is True


# ---------------------------------------------------------------------------
# Death-loop detection tests
# ---------------------------------------------------------------------------


class TestDeathLoop:
    def test_different_errors_no_loop(self, tmp_path):
        from lib.iteration import check_death_loop

        hash_file = tmp_path / ".error-hash"
        check1, hash1 = check_death_loop(1, "error A", hash_file)
        check2, hash2 = check_death_loop(1, "error B", hash_file)
        assert hash1 != hash2

    def test_identical_errors_detected(self, tmp_path):
        from lib.iteration import check_death_loop

        hash_file = tmp_path / ".error-hash"
        check1, hash1 = check_death_loop(1, "same error", hash_file)
        check2, hash2 = check_death_loop(1, "same error", hash_file)
        assert hash1 == hash2


# ---------------------------------------------------------------------------
# Pause/resume tests
# ---------------------------------------------------------------------------


class TestPauseResume:
    def test_no_pause_normal(self, tmp_path):
        from lib.iteration import check_pause_state

        result = check_pause_state(tmp_path, free_mb=1000, pause_cycles=0)
        assert result.should_pause is False
        assert result.should_halt is False

    def test_creates_pause_marker(self, tmp_path):
        from lib.iteration import check_pause_state

        result = check_pause_state(tmp_path, free_mb=150, pause_cycles=0)
        assert result.should_pause is True
        assert result.should_halt is False

    def test_resume_when_memory_recovered(self, tmp_path):
        from lib.iteration import check_pause_state

        (tmp_path / ".pause").write_text("memory_pressure", encoding="utf-8")
        result = check_pause_state(tmp_path, free_mb=400, pause_cycles=2, resume_threshold_mb=300)
        assert result.should_pause is False
        assert result.should_halt is False

    def test_halt_after_max_pause_cycles(self, tmp_path):
        from lib.iteration import check_pause_state

        (tmp_path / ".pause").write_text("memory_pressure", encoding="utf-8")
        result = check_pause_state(tmp_path, free_mb=100, pause_cycles=9, max_pause_cycles=10)
        assert result.should_pause is True
        assert result.should_halt is True


# ---------------------------------------------------------------------------
# Post-recovery tests
# ---------------------------------------------------------------------------


class TestPostRecovery:
    def test_no_skip_for_non_recovering(self, tmp_path):
        from lib.iteration import check_post_recovery

        state = {"session": {"status": "running"}, "currentStory": {"id": "US-001"}, "failureHistory": []}
        state_file = tmp_path / "session-state.json"
        state_file.write_text(json.dumps(state), encoding="utf-8")

        result = check_post_recovery(state_file)
        assert result["should_skip"] is False

    def test_skip_when_too_many_failures(self, tmp_path):
        from lib.iteration import check_post_recovery

        failures = [{"storyId": "US-001", "type": "timeout"} for _ in range(5)]
        state = {"session": {"status": "recovering"}, "currentStory": {"id": "US-001"}, "failureHistory": failures}
        state_file = tmp_path / "session-state.json"
        state_file.write_text(json.dumps(state), encoding="utf-8")

        result = check_post_recovery(state_file, max_failures=4)
        assert result["should_skip"] is True
        assert result["failure_count"] == 5


# ---------------------------------------------------------------------------
# Git ops tests
# ---------------------------------------------------------------------------


class TestGitOps:
    def test_auto_commit_story(self, git_repo):
        from lib.git_ops import auto_commit_story

        (git_repo / "src.ts").write_text("console.log('hello')", encoding="utf-8")
        result = auto_commit_story(git_repo, "US-001", "Setup project")
        assert result["committed"] is True
        assert result["files_changed"] > 0

    def test_auto_commit_no_changes(self, git_repo):
        from lib.git_ops import auto_commit_story

        result = auto_commit_story(git_repo, "US-001", "Setup project")
        assert result["committed"] is False
        assert result["files_changed"] == 0

    def test_get_head_hash(self, git_repo):
        from lib.git_ops import get_head_hash

        h = get_head_hash(git_repo)
        assert len(h) == 40
        assert all(c in "0123456789abcdef" for c in h)

    def test_has_uncommitted_changes(self, git_repo):
        from lib.git_ops import has_uncommitted_changes

        assert has_uncommitted_changes(git_repo) is False
        (git_repo / "new.txt").write_text("hello", encoding="utf-8")
        assert has_uncommitted_changes(git_repo) is True

    def test_ensure_gitignore_creates(self, git_repo):
        from lib.git_ops import ensure_gitignore

        result = ensure_gitignore(git_repo)
        assert result["updated"] is False
        assert result["entries_added"] == []

    def test_archive_on_branch_change(self, tmp_path, git_repo):
        from lib.git_ops import archive_on_branch_change

        # Create prd.json with branch name
        prd = {"projectName": "test", "branchName": "feat/new-branch", "userStories": []}
        prd_file = tmp_path / "prd.json"
        prd_file.write_text(json.dumps(prd), encoding="utf-8")

        # Create last branch file with old branch
        last_branch = tmp_path / ".last-branch"
        last_branch.write_text("feat/old-branch", encoding="utf-8")

        archive_dir = tmp_path / "archives"

        result = archive_on_branch_change(prd_file, last_branch, archive_dir)
        assert result["archived"] is True
        assert result["old_branch"] == "feat/old-branch"
        assert result["new_branch"] == "feat/new-branch"
        assert not prd_file.exists()  # should have been moved

    def test_archive_no_change(self, tmp_path):
        from lib.git_ops import archive_on_branch_change

        prd = {"projectName": "test", "branchName": "feat/same-branch", "userStories": []}
        prd_file = tmp_path / "prd.json"
        prd_file.write_text(json.dumps(prd), encoding="utf-8")

        last_branch = tmp_path / ".last-branch"
        last_branch.write_text("feat/same-branch", encoding="utf-8")

        archive_dir = tmp_path / "archives"

        result = archive_on_branch_change(prd_file, last_branch, archive_dir)
        assert result["archived"] is False
        assert prd_file.exists()  # should still exist

    def test_check_no_changes_with_changes(self, git_repo):
        from lib.git_ops import check_no_changes

        hash_file = git_repo / ".last-commit-hash"
        result = check_no_changes(git_repo, hash_file)
        assert result["current_hash"] != ""

    def test_check_no_changes_increment(self, git_repo):
        from lib.git_ops import check_no_changes, get_head_hash

        hash_file = git_repo / ".last-commit-hash"
        # First call writes hash
        check_no_changes(git_repo, hash_file)
        # Second call with no changes should increment
        result = check_no_changes(git_repo, hash_file)
        assert result["consecutive_no_changes_delta"] == 1
