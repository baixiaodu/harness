"""Tests for optimizations: audit rules, recovery fallback, consistency, metrics."""

from __future__ import annotations

import json
from pathlib import Path

import pytest


# ===========================================================================
# Audit rules: dangerous operation detection
# ===========================================================================


class TestAuditRules:
    """Verify new dangerous-operation audit rules match correctly."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        _RALPH_DIR = (
            _Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
        )
        sys.path.insert(0, str(_RALPH_DIR))
        yield

    def _check_pattern(self, pattern_str: str, text: str) -> bool:
        """Helper to test if a regex pattern matches."""
        import re
        return bool(re.search(pattern_str, text))

    # --- sudo ---
    def test_sudo_blocked(self):
        """'sudo rm -rf /' should match sudo rule."""
        assert self._check_pattern(r"sudo\s+", "sudo rm -rf /")

    def test_sudo_no_false_positive(self):
        """'psuedo' should not match."""
        assert not self._check_pattern(r"sudo\s+", "psuedo")

    # --- chmod 777 ---
    def test_chmod_777_blocked(self):
        assert self._check_pattern(r"chmod\s+.*777", 'chmod -R 777 /tmp')
        assert self._check_pattern(r"chmod\s+.*777", 'chmod 777 file.txt')

    def test_chmod_safe_allowed(self):
        """chmod 644 should not match."""
        assert not self._check_pattern(r"chmod\s+.*777", "chmod 644 file.txt")

    # --- curl | sh ---
    def test_curl_pipe_sh_blocked(self):
        assert self._check_pattern(r"curl\s+.*\|\s*(ba)?sh", "curl -sL https://example.com/install.sh | bash")
        assert self._check_pattern(r"curl\s+.*\|\s*(ba)?sh", "curl https://example.com | sh")

    def test_curl_no_pipe_allowed(self):
        assert not self._check_pattern(r"curl\s+.*\|\s*(ba)?sh", "curl -O https://example.com/file.sh")

    # --- npm global ---
    def test_npm_global_blocked(self):
        assert self._check_pattern(r"npm\s+(i|install)\s+(-g|--global)", "npm i -g typescript")
        assert self._check_pattern(r"npm\s+(i|install)\s+(-g|--global)", "npm install --global yarn")

    def test_npm_local_allowed(self):
        assert not self._check_pattern(r"npm\s+(i|install)\s+(-g|--global)", "npm install")

    # --- chown ---
    def test_chown_blocked(self):
        assert self._check_pattern(r"chown\s+", "chown user:user /data")
        assert self._check_pattern(r"chown\s+", "sudo chown -R 1000:1000 .")

    def test_chown_no_false_positive(self):
        assert not self._check_pattern(r"chown\s+", "show ownership")

    # --- Built-in defaults loaded ---
    def test_builtin_defaults_include_new_rules(self):
        """Verify tool_audit.py built-in defaults include our new rules."""
        import sys
        # Force reload by clearing cache
        import lib.tool_audit as ta
        ta.invalidate_deny_list()
        rules = ta._load_deny_list()
        reasons = [r[1] for r in rules]
        assert "Root/superuser operations prohibited" in reasons
        assert "World-writable permissions prohibited" in reasons
        assert "Remote pipe-to-shell execution prohibited" in reasons
        assert "Global npm install prohibited" in reasons
        assert "File ownership changes prohibited" in reasons


# ===========================================================================
# Recovery fallback chain
# ===========================================================================


class TestRecoveryFallbackChain:
    """Verify resolve_recovery_action uses correct escalation chain."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        _RALPH_DIR = (
            _Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
        )
        if str(_RALPH_DIR) not in sys.path:
            sys.path.insert(0, str(_RALPH_DIR))
            sys.path.insert(0, str(_RALPH_DIR / "lib"))
        yield

    def test_timeout_chain_first_attempt(self, tmp_path):
        """First timeout failure → increased_timeout."""
        from lib.recovery import resolve_recovery_action
        state_path = tmp_path / "session-state.json"
        # No failures yet — 0 previous failures
        action = resolve_recovery_action("timeout", state_path, "US-001")
        assert action == "increased_timeout"

    def test_timeout_chain_escalates_to_simplify(self, tmp_path):
        """After multiple timeouts → simplify_and_commit."""
        from lib.recovery import resolve_recovery_action
        from lib.state import init_state, record_failure

        state_path = tmp_path / "session-state.json"
        failure_path = tmp_path / "failure-snapshot.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)

        # Record 1 previous failure → chain[1] = simplify_and_commit
        record_failure(failure_path, state_path, "US-001", "Test", 1, 124, 900, 120)
        action = resolve_recovery_action("timeout", state_path, "US-001")
        assert action == "simplify_and_commit"

    def test_timeout_chain_escalates_to_skip(self, tmp_path):
        """After many timeouts → skip_story."""
        from lib.recovery import resolve_recovery_action
        from lib.state import init_state, record_failure

        state_path = tmp_path / "session-state.json"
        failure_path = tmp_path / "failure-snapshot.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)

        # Record 2+ previous failures → chain[2] = skip_story
        for i in range(2):
            record_failure(failure_path, state_path, "US-001", "Test", i + 1, 124, 900, 120)
        action = resolve_recovery_action("timeout", state_path, "US-001")
        assert action == "skip_story"

    def test_crash_chain_first_attempt(self, tmp_path):
        """First crash → retry_as_is."""
        from lib.recovery import resolve_recovery_action
        action = resolve_recovery_action("crash", tmp_path / "no-state.json", "US-001")
        assert action == "retry_as_is"

    def test_crash_chain_escalates_to_clear_cache(self, tmp_path):
        """Crash after previous failures → clear_build_cache."""
        from lib.recovery import resolve_recovery_action
        from lib.state import init_state, record_failure

        state_path = tmp_path / "session-state.json"
        failure_path = tmp_path / "failure-snapshot.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)

        record_failure(failure_path, state_path, "US-001", "Test", 1, 1, 900, 120)
        action = resolve_recovery_action("crash", state_path, "US-001")
        assert action == "clear_build_cache"

    def test_oom_chain(self, tmp_path):
        """OOM → clear_build_cache on first attempt."""
        from lib.recovery import resolve_recovery_action
        action = resolve_recovery_action("oom_kill", tmp_path / "no-state.json", "US-001")
        assert action == "clear_build_cache"

    def test_idle_loop_chain(self, tmp_path):
        """idle_loop → simplify_and_commit on first attempt."""
        from lib.recovery import resolve_recovery_action
        action = resolve_recovery_action("idle_loop", tmp_path / "no-state.json", "US-001")
        assert action == "simplify_and_commit"

    def test_unknown_type_uses_default_chain(self, tmp_path):
        """Unknown failure type → default chain (retry_as_is)."""
        from lib.recovery import resolve_recovery_action
        action = resolve_recovery_action("nonexistent_type", tmp_path / "no-state.json", "US-001")
        assert action == "retry_as_is"

    def test_missing_dependency_chain(self, tmp_path):
        """missing_dependency → reinstall_deps."""
        from lib.recovery import resolve_recovery_action
        action = resolve_recovery_action("missing_dependency", tmp_path / "no-state.json", "US-001")
        assert action == "reinstall_deps"

    def test_chain_count_failure_based_not_attempt_based(self, tmp_path):
        """Chain position is based on failure_history count, not attempt number."""
        from lib.recovery import resolve_recovery_action
        from lib.state import init_state, record_failure

        state_path = tmp_path / "session-state.json"
        failure_path = tmp_path / "failure-snapshot.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)

        # Record 3 failures — chain[-1] = skip_story
        for i in range(3):
            record_failure(failure_path, state_path, "US-001", "Test", i + 1, 124, 900, 120)
        action = resolve_recovery_action("timeout", state_path, "US-001")
        assert action == "skip_story"  # chain[3] capped at chain[-1]


# ===========================================================================
# Dual-state consistency: skip_story updates both prd.json AND session-state
# ===========================================================================


class TestOverseerSkipStoryConsistency:
    """overseer.skip_story must update BOTH prd.json and session-state.json."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        _RALPH_DIR = (
            _Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
        )
        if str(_RALPH_DIR) not in sys.path:
            sys.path.insert(0, str(_RALPH_DIR))
            sys.path.insert(0, str(_RALPH_DIR / "lib"))
        yield

    def test_skip_story_updates_both(self, tmp_path):
        """skip_story should update prd.json AND session-state.json."""
        from lib.overseer import skip_story
        from lib.state import init_state, load_state

        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({
            "userStories": [
                {"id": "US-001", "passes": False},
                {"id": "US-002", "passes": False},
            ]
        }), encoding="utf-8")

        state_path = tmp_path / "session-state.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10,
                   prd_path=prd_path)

        skip_story("US-001", prd_path, "Too many failures", state_path=state_path)

        # prd.json updated
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        assert prd["userStories"][0]["skipped"] is True
        assert prd["userStories"][0]["passes"] is True

        # session-state.json updated
        state = load_state(state_path)
        assert "US-001" in state.skipped_stories
        assert "US-001" not in state.pending_stories
        assert state.session.status == "needs_review"

    def test_skip_story_without_state_path_still_updates_prd(self, tmp_path):
        """skip_story without state_path should still update prd.json."""
        from lib.overseer import skip_story

        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({
            "userStories": [
                {"id": "US-001", "passes": False},
            ]
        }), encoding="utf-8")

        # No state_path passed
        skip_story("US-001", prd_path, "test")

        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        assert prd["userStories"][0]["skipped"] is True

    def test_skip_story_best_effort_on_missing_state(self, tmp_path):
        """Missing state_path should not crash."""
        from lib.overseer import skip_story

        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({
            "userStories": [{"id": "US-001", "passes": False}]
        }), encoding="utf-8")
        missing_state = tmp_path / "nonexistent.json"

        # Should not raise
        skip_story("US-001", prd_path, "test", state_path=missing_state)

        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        assert prd["userStories"][0]["skipped"] is True


class TestRecoverySkipStoryConsistency:
    """recovery.skip_story must update BOTH session-state and prd.json."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        _RALPH_DIR = (
            _Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
        )
        if str(_RALPH_DIR) not in sys.path:
            sys.path.insert(0, str(_RALPH_DIR))
            sys.path.insert(0, str(_RALPH_DIR / "lib"))
        yield

    def test_skip_story_updates_both(self, tmp_path):
        """recovery.skip_story should update session-state AND prd.json."""
        from lib.recovery import skip_story
        from lib.state import init_state, load_state

        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({
            "userStories": [
                {"id": "US-001", "passes": False},
                {"id": "US-002", "passes": False},
            ]
        }), encoding="utf-8")

        state_path = tmp_path / "session-state.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10,
                   prd_path=prd_path)

        skip_story("US-001", state_path, "max_retries_exceeded", prd_path=prd_path)

        # session-state updated
        state = load_state(state_path)
        assert "US-001" in state.skipped_stories
        assert state.session.status == "needs_review"

        # prd.json updated
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        assert prd["userStories"][0]["skipped"] is True
        assert prd["userStories"][0]["passes"] is True

    def test_skip_story_without_prd_still_updates_state(self, tmp_path):
        """skip_story without prd_path should still update session-state."""
        from lib.recovery import skip_story
        from lib.state import init_state, load_state

        state_path = tmp_path / "session-state.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        from lib.state import save_state
        state = load_state(state_path)
        state.pending_stories = ["US-001", "US-002"]
        save_state(state_path, state)

        # No prd_path passed
        skip_story("US-001", state_path, "test")

        state = load_state(state_path)
        assert "US-001" in state.skipped_stories
        assert "US-001" not in state.pending_stories

    def test_skip_story_with_corrupt_prd_does_not_crash(self, tmp_path):
        """Corrupt prd.json should not crash skip_story."""
        from lib.recovery import skip_story
        from lib.state import init_state, load_state

        prd_path = tmp_path / "prd.json"
        prd_path.write_text("{corrupt json", encoding="utf-8")

        state_path = tmp_path / "session-state.json"
        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        from lib.state import save_state
        state = load_state(state_path)
        state.pending_stories = ["US-001"]
        save_state(state_path, state)

        # Should not crash
        skip_story("US-001", state_path, "test", prd_path=prd_path)

        state = load_state(state_path)
        assert "US-001" in state.skipped_stories


# ===========================================================================
# record_story_complete idempotency
# ===========================================================================


class TestRecordStoryCompleteIdempotent:
    """record_story_complete must be idempotent."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        _RALPH_DIR = (
            _Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
        )
        if str(_RALPH_DIR) not in sys.path:
            sys.path.insert(0, str(_RALPH_DIR))
            sys.path.insert(0, str(_RALPH_DIR / "lib"))
        yield

    def test_double_complete_does_not_duplicate(self, state_path):
        """Calling record_story_complete twice for same story should not duplicate."""
        from lib import state as st

        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        st.save_state(state_path, st.load_state(state_path).model_copy(
            update={"pending_stories": ["US-001", "US-002"]}
        ))

        st.record_story_complete(state_path, "US-001", 0, 60)
        st.record_story_complete(state_path, "US-001", 0, 60)  # Second call

        state = st.load_state(state_path)
        assert len(state.completed_stories) == 1
        assert [s.id for s in state.completed_stories] == ["US-001"]

    def test_double_complete_preserves_other_stories(self, state_path):
        """Idempotent check should not affect other stories."""
        from lib import state as st

        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        st.save_state(state_path, st.load_state(state_path).model_copy(
            update={"pending_stories": ["US-001", "US-002", "US-003"]}
        ))

        st.record_story_complete(state_path, "US-001", 0, 60)
        st.record_story_complete(state_path, "US-001", 0, 60)  # Idempotent
        st.record_story_complete(state_path, "US-002", 0, 120)

        state = st.load_state(state_path)
        assert len(state.completed_stories) == 2
        assert "US-003" in state.pending_stories  # US-003 not affected


# ===========================================================================
# Status metrics helpers
# ===========================================================================


class TestMetricsHelpers:
    """Unit tests for status.py metrics formatting helpers."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        # Add harness package root
        _HARNESS_DIR = (
            _Path(__file__).parent.parent
        )
        if str(_HARNESS_DIR) not in sys.path:
            sys.path.insert(0, str(_HARNESS_DIR))
        yield

    def test_fmt_duration_seconds(self):
        from harness.commands.status import _fmt_duration
        assert _fmt_duration(30) == "30s"
        assert _fmt_duration(0) == "0s"

    def test_fmt_duration_minutes(self):
        from harness.commands.status import _fmt_duration
        assert _fmt_duration(150) == "2m 30s"
        assert _fmt_duration(60) == "1m 0s"

    def test_fmt_duration_hours(self):
        from harness.commands.status import _fmt_duration
        result = _fmt_duration(3661)
        assert "h" in result
        assert "m" in result

    def test_pct(self):
        from harness.commands.status import _pct
        assert _pct(5, 10) == "50%"
        assert _pct(0, 10) == "0%"

    def test_pct_zero_total(self):
        from harness.commands.status import _pct
        assert _pct(5, 0) == "N/A"

    def test_trend_sparkline_all_success(self):
        from harness.commands.status import _trend_sparkline
        history = [{"exit_code": 0}, {"exit_code": 0}, {"exit_code": 0}]
        result = _trend_sparkline(history)
        assert "▁" in result
        assert "▄" not in result
        assert "█" not in result

    def test_trend_sparkline_mixed(self):
        from harness.commands.status import _trend_sparkline
        history = [
            {"exit_code": 0},
            {"exit_code": 124},
            {"exit_code": 1},
            {"exit_code": 0},
        ]
        result = _trend_sparkline(history)
        assert "▁" in result  # success
        assert "▄" in result  # timeout
        assert "█" in result  # crash

    def test_trend_sparkline_empty(self):
        from harness.commands.status import _trend_sparkline
        assert _trend_sparkline([]) == ""

    def test_metrics_show_status_returns_zero(self, state_path):
        """_show_status should return 0 (success)."""
        from harness.commands.status import _show_status
        data = {
            "session": {"status": "running", "id": "test", "tool": "claude",
                        "currentIteration": 1, "maxIterations": 10},
            "currentStory": {"id": "US-001", "title": "Test", "attemptNumber": 1},
            "pendingStories": ["US-001"],
            "completedStories": [],
            "skippedStories": [],
            "failureHistory": [],
        }
        assert _show_status(data, "test-project") == 0


# ===========================================================================
# Working tree size guard
# ===========================================================================


class TestWorkingTreeSizeGuard:
    """Stash should fall back to commit when working tree is too large."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        _RALPH_DIR = (
            _Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
        )
        if str(_RALPH_DIR) not in sys.path:
            sys.path.insert(0, str(_RALPH_DIR))
            sys.path.insert(0, str(_RALPH_DIR / "lib"))
        yield

    def test_check_working_tree_size_empty(self, project_dir):
        """Clean tree should have 0 untracked files."""
        from lib.state import _check_working_tree_size

        import subprocess
        subprocess.run(["git", "init"], cwd=project_dir, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"],
                       cwd=project_dir, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"],
                       cwd=project_dir, capture_output=True)
        (project_dir / "README.md").write_text("# Test", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=project_dir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=project_dir, capture_output=True)

        count = _check_working_tree_size(project_dir)
        assert count == 0

    def test_check_working_tree_size_with_files(self, project_dir):
        """Untracked files should be counted."""
        from lib.state import _check_working_tree_size

        import subprocess
        subprocess.run(["git", "init"], cwd=project_dir, capture_output=True)
        (project_dir / "new_file.py").write_text("print('hello')", encoding="utf-8")

        count = _check_working_tree_size(project_dir)
        assert count == 1

    def test_ensure_bloat_gitignore_adds_dirs(self, project_dir):
        """_ensure_bloat_gitignore should add existing large dirs to .gitignore."""
        from lib.state import _ensure_bloat_gitignore

        # Create a node_modules directory
        (project_dir / "node_modules").mkdir()
        (project_dir / "node_modules" / "some-pkg").mkdir()

        _ensure_bloat_gitignore(project_dir)

        gitignore = project_dir / ".gitignore"
        assert gitignore.exists()
        content = gitignore.read_text(encoding="utf-8")
        assert "node_modules/" in content

    def test_ensure_bloat_gitignore_skips_nonexistent(self, project_dir):
        """Should not add directories that don't exist."""
        from lib.state import _ensure_bloat_gitignore

        _ensure_bloat_gitignore(project_dir)

        gitignore = project_dir / ".gitignore"
        if gitignore.exists():
            content = gitignore.read_text(encoding="utf-8")
            # Should not contain entries for dirs that don't exist (no .ralph/)
            assert not any(d in content for d in ["venv/", "target/"])

    def test_snapshot_clean_tree_returns_none(self, state_path, project_dir):
        """Clean git tree should not create a snapshot (regression test)."""
        from lib import state as st

        import subprocess
        subprocess.run(["git", "init"], cwd=project_dir, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"],
                       cwd=project_dir, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"],
                       cwd=project_dir, capture_output=True)
        (project_dir / "README.md").write_text("# Test", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=project_dir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=project_dir, capture_output=True)

        st.init_state(state_path, "test", str(project_dir), "ralph-test", "claude", 10)
        entry = st.snapshot_working_tree(state_path, project_dir, "US-001")
        assert entry is None


# ===========================================================================
# handle_failure bug fix: output variable initialization
# ===========================================================================


class TestHandleFailureOutputInit:
    """Verify output variable is properly initialized before use."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        import sys
        from pathlib import Path as _Path
        _RALPH_DIR = (
            _Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
        )
        if str(_RALPH_DIR) not in sys.path:
            sys.path.insert(0, str(_RALPH_DIR))
            sys.path.insert(0, str(_RALPH_DIR / "lib"))
        yield

    def test_handle_failure_no_output_error(self, tmp_path):
        """handle_failure should not crash on output variable (regression test)."""
        from lib.recovery import handle_failure
        from lib.state import init_state, record_failure

        ralph_dir = tmp_path / "ralph"
        ralph_dir.mkdir()
        state_path = tmp_path / "session-state.json"
        failure_path = tmp_path / "failure-snapshot.json"
        project_dir = tmp_path / "project"
        project_dir.mkdir()

        init_state(state_path, "test", str(project_dir), "ralph-test", "claude", 10)
        record_failure(failure_path, state_path, "US-001", "Test", 1, 1, 900, 120)

        # Should not raise UnboundLocalError for 'output'
        result = handle_failure(failure_path, state_path, project_dir, ralph_dir)
        assert result in ("recover_and_retry", "skip_story", "no_failure")
