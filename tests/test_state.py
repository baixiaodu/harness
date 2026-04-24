"""Tests for state.py — session state management, failure recording, snapshots."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lib import state as st
from lib.schemas import SessionState


class TestInitState:
    def test_basic_init(self, state_path):
        """Initialize a fresh session state."""
        state = st.init_state(
            state_path, "test-app", "/tmp/projects/test-app",
            "ralph-test-app", "claude", 10,
        )
        assert state.project == "test-app"
        assert state.session.status == "running"
        assert state.session.tool == "claude"
        assert state.session.max_iterations == 10
        assert state.session.current_iteration == 0
        assert state.pending_stories == []
        assert state.completed_stories == []
        # Verify it was written to disk
        assert state_path.exists()

    def test_init_with_prd(self, state_path, sample_prd_path):
        """Init should read pending/completed stories from prd.json."""
        state = st.init_state(
            state_path, "test-app", "/tmp", "ralph-test", "claude", 10,
            prd_path=sample_prd_path,
        )
        assert "US-001" in state.pending_stories
        assert "US-002" in state.pending_stories
        assert "US-003" in state.pending_stories
        assert len(state.completed_stories) == 0

    def test_init_with_some_completed(self, state_path, sample_prd_path):
        """PRD with some stories already complete."""
        data = json.loads(sample_prd_path.read_text(encoding="utf-8"))
        data["userStories"][0]["passes"] = True
        data["userStories"][1]["passes"] = True
        sample_prd_path.write_text(json.dumps(data), encoding="utf-8")

        state = st.init_state(
            state_path, "test-app", "/tmp", "ralph-test", "claude", 10,
            prd_path=sample_prd_path,
        )
        assert "US-003" in state.pending_stories
        assert any(s.id == "US-001" for s in state.completed_stories)
        assert any(s.id == "US-002" for s in state.completed_stories)

    def test_atomic_write_no_tmp_leftover(self, state_path):
        """After init, the .tmp file should be cleaned up."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        tmp_file = state_path.with_suffix(state_path.suffix + ".tmp")
        assert not tmp_file.exists()


class TestLoadSaveState:
    def test_roundtrip(self, state_path):
        """Load what was saved."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        loaded = st.load_state(state_path)
        assert loaded.project == "test"
        assert loaded.session.status == "running"

    def test_corrupted_state_raises(self, state_path):
        """Loading corrupt JSON should raise."""
        state_path.write_text("{invalid json", encoding="utf-8")
        with pytest.raises(Exception):
            st.load_state(state_path)


class TestUpdateIteration:
    def test_first_iteration(self, state_path):
        """Update after first successful iteration."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        state = st.update_iteration(
            state_path, iteration=1, exit_code=0, duration=30,
            story_id="US-001", story_title="Scaffold",
            pending_ids=["US-002", "US-003"],
            session_name="ralph-test", timeout=900,
        )
        assert state.session.current_iteration == 1
        assert state.session.status == "running"
        assert state.current_story.id == "US-001"
        assert state.current_story.attempt_number == 1

    def test_iteration_timeout(self, state_path):
        """Timeout (exit 124) should set status to recovering."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        state = st.update_iteration(
            state_path, iteration=1, exit_code=124, duration=900,
            story_id="US-001", story_title="Scaffold",
            pending_ids=["US-001", "US-002"],
            session_name="ralph-test", timeout=900,
        )
        assert state.session.status == "recovering"

    def test_iteration_crash(self, state_path):
        """Crash (exit non-zero) should set status to recovering."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        state = st.update_iteration(
            state_path, iteration=1, exit_code=1, duration=30,
            story_id="US-001", story_title="Scaffold",
            pending_ids=["US-001", "US-002"],
            session_name="ralph-test", timeout=900,
        )
        assert state.session.status == "recovering"

    def test_attempt_increment_on_failure(self, state_path):
        """Same story failing should increment attempt_number."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        # First failure
        st.update_iteration(
            state_path, 1, 1, 30, "US-001", "Scaffold",
            ["US-001", "US-002"], "ralph-test", 900,
        )
        # Second failure on same story
        state = st.update_iteration(
            state_path, 2, 1, 30, "US-001", "Scaffold",
            ["US-001", "US-002"], "ralph-test", 900,
        )
        assert state.current_story.attempt_number == 2

    def test_attempt_reset_on_new_story(self, state_path):
        """New story should reset attempt_number to 1."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        st.update_iteration(
            state_path, 1, 1, 30, "US-001", "Scaffold",
            ["US-001", "US-002"], "ralph-test", 900,
        )
        # Switch to US-002
        state = st.update_iteration(
            state_path, 2, 0, 30, "US-002", "Login",
            ["US-002", "US-003"], "ralph-test", 600,
        )
        assert state.current_story.attempt_number == 1


class TestRecordFailure:
    def test_record_failure_basic(self, state_path, failure_path):
        """Record a basic timeout failure."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        snap, state = st.record_failure(
            failure_path, state_path,
            "US-001", "Scaffold", 1, 124, 900, 120,
        )
        assert snap.story_id == "US-001"
        assert snap.failure_type == "timeout"
        assert snap.exit_code == 124
        assert len(state.failure_history) == 1
        assert state.failure_history[0].failure_type == "timeout"

    def test_record_failure_oom(self, state_path, failure_path):
        """OOM kill should be classified correctly."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        snap, state = st.record_failure(
            failure_path, state_path,
            "US-001", "Scaffold", 1, 137, 900, 300,
        )
        assert snap.failure_type == "oom_kill"

    def test_failure_increments_history(self, state_path, failure_path):
        """Multiple failures should accumulate in history."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        for i in range(3):
            st.record_failure(
                failure_path, state_path,
                "US-001", "Scaffold", i + 1, 124, 900, 120,
            )
        state = st.load_state(state_path)
        assert len(state.failure_history) == 3

    def test_failure_without_existing_state(self, failure_path, tmp_path):
        """record_failure should create state if it doesn't exist."""
        state_path = tmp_path / "session-state.json"
        snap, state = st.record_failure(
            failure_path, state_path,
            "US-001", "Scaffold", 1, 124, 900, 120,
        )
        assert snap.story_id == "US-001"
        assert state_path.exists()


class TestRecordStoryComplete:
    def test_complete_moves_story(self, state_path):
        """Completing a story should move it from pending to completed."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        # Manually set pending
        st.save_state(state_path, st.load_state(state_path).model_copy(
            update={"pending_stories": ["US-001", "US-002"]}
        ))
        state = st.record_story_complete(state_path, "US-001", 0, 60)
        assert "US-001" not in state.pending_stories
        assert any(s.id == "US-001" for s in state.completed_stories)

    def test_complete_multiple(self, state_path):
        """Multiple completions should accumulate."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        st.save_state(state_path, st.load_state(state_path).model_copy(
            update={"pending_stories": ["US-001", "US-002", "US-003"]}
        ))
        st.record_story_complete(state_path, "US-001", 0, 60)
        st.record_story_complete(state_path, "US-002", 0, 120)
        state = st.load_state(state_path)
        assert len(state.completed_stories) == 2


class TestMarkSessionStatus:
    def test_mark_complete(self, state_path):
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        state = st.mark_session_status(state_path, "complete")
        assert state.session.status == "complete"

    def test_invalid_transition_raises(self, state_path):
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        st.mark_session_status(state_path, "complete")
        with pytest.raises(ValueError):
            st.mark_session_status(state_path, "running")


class TestPhaseManagement:
    def test_set_phase(self, state_path):
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        state = st.set_phase(state_path, 1, 3, "Scaffold")
        assert state.phase is not None
        assert state.phase.current == 1
        assert state.phase.total == 3
        assert state.phase.title == "Scaffold"

    def test_reset_for_phase(self, state_path, sample_prd_path):
        """Reset should update currentStory from new PRD."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        state = st.reset_for_phase(state_path, sample_prd_path)
        assert state.current_story.id == "US-001"
        assert state.current_story.attempt_number == 1
        assert "US-001" in state.pending_stories


class TestFailureSnapshotting:
    def test_snapshot_clean_tree_returns_none(self, state_path, project_dir):
        """Clean git tree should not create a snapshot."""
        # Init git repo
        import subprocess
        subprocess.run(["git", "init"], cwd=project_dir, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"],
                       cwd=project_dir, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"],
                       cwd=project_dir, capture_output=True)
        # Initial commit (required for stash)
        (project_dir / "README.md").write_text("# Test", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=project_dir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=project_dir, capture_output=True)

        st.init_state(state_path, "test", str(project_dir), "ralph-test", "claude", 10)
        entry = st.snapshot_working_tree(state_path, project_dir, "US-001")
        assert entry is None  # clean tree

    def test_ensure_ralph_gitignore(self, project_dir):
        """Should add .ralph/ to .gitignore."""
        # Init git
        import subprocess
        subprocess.run(["git", "init"], cwd=project_dir, capture_output=True)
        # Create .ralph dir so ensure_ralph_gitignore doesn't early-return
        (project_dir / ".ralph").mkdir(exist_ok=True)
        st.ensure_ralph_gitignore(project_dir)
        gitignore = project_dir / ".gitignore"
        assert gitignore.exists()
        content = gitignore.read_text(encoding="utf-8")
        assert ".ralph/" in content

    def test_get_timeout_override_no_file(self, recovery_path):
        """No recovery file = return 0."""
        result = st.get_timeout_override(recovery_path, "US-001")
        assert result == 0

    def test_set_and_get_timeout_override(self, recovery_path):
        """Set then get should match."""
        st.set_timeout_override(recovery_path, "US-001", 1800)
        result = st.get_timeout_override(recovery_path, "US-001")
        assert result == 1800

    def test_second_timeout_override_increments(self, recovery_path):
        """Multiple overrides should accumulate counts."""
        st.set_timeout_override(recovery_path, "US-001", 1800)
        st.set_timeout_override(recovery_path, "US-002", 1200)
        config = st.set_timeout_override(recovery_path, "US-001", 3600)
        assert config.total_recovery_count == 3
        assert config.story_timeout_overrides["US-001"] == 3600


class TestRecoveryContext:
    def test_build_context_no_state(self, tmp_path):
        """Missing state file should raise."""
        path = tmp_path / "nonexistent.json"
        with pytest.raises(FileNotFoundError):
            st.build_recovery_context(path)

    def test_build_context_with_state(self, state_path):
        """Should return recovery context dict."""
        st.init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        ctx = st.build_recovery_context(state_path)
        assert ctx is not None
        assert ctx["mode"] == "recovery"
        assert ctx["remainingIterations"] == 10
