"""Tests for workflow_guard — story order validation, session state transitions."""

from __future__ import annotations

import json

import pytest

from lib import workflow_guard as wg


class TestValidateStateTransition:
    def test_running_to_complete(self):
        ok, reason = wg.validate_state_transition("running", "complete")
        assert ok

    def test_running_to_recovering(self):
        ok, reason = wg.validate_state_transition("running", "recovering")
        assert ok

    def test_complete_to_running(self):
        ok, reason = wg.validate_state_transition("complete", "running")
        assert not ok  # terminal state

    def test_terminal_immutable(self):
        ok, reason = wg.validate_state_transition("stopped_max_iterations", "running")
        assert not ok
        assert "Terminal" in reason

    def test_recovering_to_running(self):
        ok, reason = wg.validate_state_transition("recovering", "running")
        assert ok

    def test_needs_review_has_no_outgoing(self):
        ok, reason = wg.validate_state_transition("needs_review", "running")
        assert not ok

    def test_crashed_has_no_outgoing(self):
        ok, reason = wg.validate_state_transition("crashed", "running")
        assert not ok

    def test_recovering_to_needs_review(self):
        ok, reason = wg.validate_state_transition("recovering", "needs_review")
        assert ok

    def test_unknown_status_rejected(self):
        ok, reason = wg.validate_state_transition("unknown", "running")
        assert not ok
        assert "Unknown" in reason

    def test_running_to_stopped_max_iterations(self):
        ok, reason = wg.validate_state_transition("running", "stopped_max_iterations")
        assert ok

    def test_running_to_stopped_all_skipped(self):
        ok, reason = wg.validate_state_transition("running", "stopped_all_skipped")
        assert ok

    def test_running_to_timed_out(self):
        ok, reason = wg.validate_state_transition("running", "timed_out")
        assert ok

    def test_running_to_crashed(self):
        ok, reason = wg.validate_state_transition("running", "crashed")
        assert ok

    def test_self_transition_is_allowed(self):
        """Transition to same status should always be OK."""
        for status in ["running", "recovering", "needs_review"]:
            ok, reason = wg.validate_state_transition(status, status)
            assert ok, f"Self-transition {status} -> {status} should be allowed"


class TestValidateStoryOrder:
    def test_sequential_valid(self, sample_prd_path):
        """All stories pending, no completed ones — valid."""
        ok, first_pending, violation = wg.validate_story_order(sample_prd_path)
        assert ok
        assert first_pending == "US-001"
        assert violation is None

    def test_first_two_complete_valid(self, sample_prd_path):
        """US-001 and US-002 complete, US-003 pending — valid prefix."""
        data = json.loads(sample_prd_path.read_text(encoding="utf-8"))
        data["userStories"][0]["passes"] = True
        data["userStories"][1]["passes"] = True
        sample_prd_path.write_text(json.dumps(data), encoding="utf-8")

        ok, first_pending, violation = wg.validate_story_order(sample_prd_path)
        assert ok
        assert first_pending == "US-003"

    def test_skip_middle_violation(self, sample_prd_path):
        """US-001 complete, US-002 pending, US-003 complete — violation (gap)."""
        data = json.loads(sample_prd_path.read_text(encoding="utf-8"))
        data["userStories"][0]["passes"] = True
        data["userStories"][2]["passes"] = True  # skip US-002
        sample_prd_path.write_text(json.dumps(data), encoding="utf-8")

        ok, first_pending, violation = wg.validate_story_order(sample_prd_path)
        assert not ok
        assert violation is not None
        assert "US-003" in violation
        assert "US-002" in violation

    def test_all_complete(self, sample_prd_path):
        """All stories passes: true — valid, no pending."""
        data = json.loads(sample_prd_path.read_text(encoding="utf-8"))
        for story in data["userStories"]:
            story["passes"] = True
        sample_prd_path.write_text(json.dumps(data), encoding="utf-8")

        ok, first_pending, violation = wg.validate_story_order(sample_prd_path)
        assert ok
        assert first_pending == ""  # no pending

    def test_missing_prd_file(self, tmp_path):
        """Non-existent PRD path should fail gracefully."""
        missing = tmp_path / "nonexistent.json"
        ok, first_pending, violation = wg.validate_story_order(missing)
        assert not ok
        assert "not found" in violation

    def test_invalid_json(self, tmp_path):
        """Invalid JSON should fail gracefully."""
        bad = tmp_path / "bad.json"
        bad.write_text("not json", encoding="utf-8")
        ok, first_pending, violation = wg.validate_story_order(bad)
        assert not ok
        assert "Invalid JSON" in violation

    def test_empty_stories(self, tmp_path):
        """Empty userStories array should be valid."""
        empty = tmp_path / "empty.json"
        empty.write_text('{"userStories": []}', encoding="utf-8")
        ok, first_pending, violation = wg.validate_story_order(empty)
        assert ok
        assert first_pending == ""
        assert violation is None

    def test_single_story_complete(self, tmp_path):
        """Single story marked complete — valid."""
        path = tmp_path / "prd.json"
        path.write_text(json.dumps({
            "userStories": [{"id": "US-001", "passes": True}]
        }), encoding="utf-8")
        ok, first_pending, violation = wg.validate_story_order(path)
        assert ok

    def test_missing_passes_field(self, tmp_path):
        """Story without 'passes' should be treated as not done."""
        path = tmp_path / "prd.json"
        path.write_text(json.dumps({
            "userStories": [{"id": "US-001"}, {"id": "US-002", "passes": True}]
        }), encoding="utf-8")
        ok, first_pending, violation = wg.validate_story_order(path)
        assert not ok  # US-002 passes before US-001
        assert violation is not None


class TestEnforceSequentialExecution:
    def test_current_is_first_pending(self, sample_prd_path):
        """Working on US-001 while it's the first pending story."""
        ok, violation = wg.enforce_sequential_execution(sample_prd_path, "US-001")
        assert ok

    def test_current_is_second(self, sample_prd_path):
        """Trying to work on US-002 while US-001 is still pending."""
        ok, violation = wg.enforce_sequential_execution(sample_prd_path, "US-002")
        assert not ok
        assert violation is not None

    def test_all_complete_no_enforcement(self, tmp_path):
        """All complete — enforcement should pass for any story."""
        path = tmp_path / "prd.json"
        path.write_text(json.dumps({
            "userStories": [
                {"id": "US-001", "passes": True},
                {"id": "US-002", "passes": True},
            ]
        }), encoding="utf-8")
        ok, violation = wg.enforce_sequential_execution(path, "anything")
        assert ok


class TestValidateSessionCanStart:
    def test_no_state_file(self, tmp_path):
        """No state file = can start."""
        path = tmp_path / "session-state.json"
        ok, reason = wg.validate_session_can_start(path)
        assert ok

    def test_running_session_blocked(self, state_path):
        """Running session should not allow a new start."""
        from lib.state import init_state

        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        ok, reason = wg.validate_session_can_start(state_path)
        assert not ok
        assert "already running" in reason

    def test_complete_session_can_start(self, state_path):
        """Completed session should allow starting fresh."""
        from lib.state import init_state, mark_session_status

        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        mark_session_status(state_path, "complete")
        ok, reason = wg.validate_session_can_start(state_path)
        assert ok

    def test_recovering_session_blocked(self, state_path):
        """Recovering session should be blocked."""
        from lib.state import init_state, mark_session_status

        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        mark_session_status(state_path, "recovering")
        ok, reason = wg.validate_session_can_start(state_path)
        assert not ok
        assert "recovery" in reason

    def test_needs_review_blocked(self, state_path):
        """Needs review should be blocked."""
        from lib.state import init_state, mark_session_status

        init_state(state_path, "test", "/tmp", "ralph-test", "claude", 10)
        mark_session_status(state_path, "needs_review")
        ok, reason = wg.validate_session_can_start(state_path)
        assert not ok
        assert "review" in reason

    def test_corrupt_state_allows_start(self, tmp_path):
        """Corrupted state file should allow overwrite."""
        path = tmp_path / "session-state.json"
        path.write_text("not valid json", encoding="utf-8")
        ok, reason = wg.validate_session_can_start(path)
        assert ok
