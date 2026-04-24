"""Tests for Pydantic schema models — serialization, aliases, validation."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from lib.schemas import (
    AlertEntry,
    CurrentStory,
    FailureSnapshot,
    HeartbeatInfo,
    RecoveryConfig,
    SessionInfo,
    SessionState,
    CompletedStory,
)

CST8 = timezone(timedelta(hours=8))


class TestSessionState:
    def test_default_construction(self):
        """SessionState can be built with defaults (minimal valid state)."""
        state = SessionState(
            project="test",
            project_dir="/tmp",
            session=SessionInfo(
                id="sess-1",
                started_at=datetime.now(CST8),
                tool="claude",
                tmux_session="ralph-test",
                max_iterations=10,
                current_iteration=0,
                last_iteration_end=datetime.now(CST8),
                last_exit_code=0,
                status="running",
            ),
        )
        assert state.project == "test"
        assert state.session.status == "running"
        assert state.pending_stories == []
        assert state.completed_stories == []
        assert state.failure_history == []
        assert state.version == 1

    def test_serialization_roundtrip(self, tmp_path):
        """Writing and reading a state file should preserve all fields."""
        now = datetime.now(CST8)
        state = SessionState(
            project="myapp",
            project_dir="/home/projects/myapp",
            session=SessionInfo(
                id="sess-1",
                started_at=now,
                tool="claude",
                tmux_session="ralph-myapp",
                max_iterations=10,
                current_iteration=3,
                last_iteration_end=now,
                last_exit_code=0,
                status="running",
            ),
            current_story=CurrentStory(
                id="US-002",
                title="Login page",
                attempt_number=1,
                started_at=now,
                timeout_seconds=600,
            ),
            pending_stories=["US-002", "US-003"],
            completed_stories=[],
            heart_beat=HeartbeatInfo(last_write=now),
        )

        path = tmp_path / "session-state.json"
        state.to_file(path)

        loaded = SessionState.from_file(path)
        assert loaded.project == "myapp"
        assert loaded.session.id == "sess-1"
        assert loaded.session.current_iteration == 3
        assert loaded.current_story.id == "US-002"
        assert loaded.current_story.attempt_number == 1
        assert loaded.pending_stories == ["US-002", "US-003"]

    def test_alias_serialization(self):
        """Verify camelCase aliases are used in JSON output."""
        state = SessionState(
            project="test",
            project_dir="/tmp",
            session=SessionInfo(
                id="sess-1",
                started_at=datetime.now(CST8),
                tool="claude",
                tmux_session="tmux-test",
                max_iterations=5,
                current_iteration=1,
                last_iteration_end=datetime.now(CST8),
                last_exit_code=0,
                status="running",
            ),
            pending_stories=["US-002"],
        )
        raw = json.loads(state.model_dump_json(by_alias=True))
        assert raw["projectDir"] == "/tmp"
        assert raw["session"]["tmuxSession"] == "tmux-test"
        assert raw["session"]["currentIteration"] == 1
        assert raw["pendingStories"] == ["US-002"]

    def test_alias_deserialization(self):
        """Verify camelCase aliases are accepted on read."""
        raw = {
            "project": "test",
            "projectDir": "/tmp",
            "session": {
                "id": "sess-1",
                "startedAt": "2026-04-24T10:00:00+08:00",
                "tool": "claude",
                "tmuxSession": "ralph-test",
                "maxIterations": 10,
                "currentIteration": 0,
                "lastIterationEnd": "2026-04-24T10:00:00+08:00",
                "lastExitCode": 0,
                "status": "running",
            },
            "pendingStories": ["US-001"],
            "completedStories": [],
            "failureHistory": [],
            "heartBeat": {
                "lastWrite": "2026-04-24T10:00:00+08:00",
            },
        }
        state = SessionState.model_validate(raw)
        assert state.project_dir == "/tmp"
        assert state.session.tmux_session == "ralph-test"
        assert state.session.max_iterations == 10

    def test_invalid_status_rejected(self):
        """An unknown session status should raise ValidationError."""
        with pytest.raises(ValidationError):
            SessionInfo(
                id="bad",
                started_at=datetime.now(CST8),
                tool="claude",
                tmux_session="x",
                max_iterations=1,
                current_iteration=0,
                last_iteration_end=datetime.now(CST8),
                last_exit_code=0,
                status="invalid_status_xyz",
            )

    def test_tmp_file_cleanup_on_write_failure(self, tmp_path):
        """If to_file fails, the .tmp file should be cleaned up."""
        state = SessionState(
            project="test",
            project_dir="/tmp",
            session=SessionInfo(
                id="sess-1",
                started_at=datetime.now(CST8),
                tool="claude",
                tmux_session="x",
                max_iterations=1,
                current_iteration=0,
                last_iteration_end=datetime.now(CST8),
                last_exit_code=0,
                status="running",
            ),
        )
        path = tmp_path / "nosuchdir" / "state.json"
        tmp_path_candidate = path.with_suffix(".tmp")
        assert not tmp_path_candidate.exists()
        with pytest.raises(FileNotFoundError):
            state.to_file(path)
        # The .tmp file should not linger
        assert not tmp_path_candidate.exists()


class TestFailureSnapshot:
    def test_minimal_construction(self):
        snap = FailureSnapshot(
            story_id="US-001",
            story_title="Login",
            iteration=1,
            attempt_number=1,
            exit_code=124,
            failure_type="timeout",
            timeout_seconds=900,
            duration_seconds=120,
            timestamp=datetime.now(CST8),
            diagnosis={"category": "timeout", "details": "timed out"},
        )
        assert snap.story_id == "US-001"
        assert snap.failure_type == "timeout"
        assert snap.version == 1

    def test_roundtrip(self, tmp_path):
        snap = FailureSnapshot(
            story_id="US-002",
            story_title="Dashboard",
            iteration=3,
            attempt_number=2,
            exit_code=137,
            failure_type="oom_kill",
            timeout_seconds=1200,
            duration_seconds=300,
            timestamp=datetime.now(CST8),
            last_output_lines=["line1", "line2"],
            diagnosis={"category": "oom_kill", "details": "OOM killer"},
        )
        path = tmp_path / "failure-snapshot.json"
        snap.to_file(path)
        loaded = FailureSnapshot.from_file(path)
        assert loaded.story_id == "US-002"
        assert loaded.failure_type == "oom_kill"
        assert loaded.last_output_lines == ["line1", "line2"]
        assert loaded.diagnosis.category == "oom_kill"


class TestRecoveryConfig:
    def test_roundtrip(self, tmp_path):
        config = RecoveryConfig(
            project="test",
            story_timeout_overrides={"US-001": 1200},
            total_recovery_count=1,
        )
        path = tmp_path / "recovery-config.json"
        config.to_file(path)
        loaded = RecoveryConfig.from_file(path)
        assert loaded.story_timeout_overrides == {"US-001": 1200}
        assert loaded.total_recovery_count == 1

    def test_empty_config(self, tmp_path):
        """RecoveryConfig should work with default values."""
        path = tmp_path / "recovery-config.json"
        # No existing file — from_file should fail
        with pytest.raises(FileNotFoundError):
            RecoveryConfig.from_file(path)


class TestHeartbeatInfo:
    def test_defaults(self):
        hb = HeartbeatInfo()
        assert hb.stale_threshold_seconds == 600

    def test_alias(self):
        raw = {"lastWrite": "2026-04-24T10:00:00+08:00", "staleThresholdSeconds": 300}
        hb = HeartbeatInfo.model_validate(raw)
        assert hb.stale_threshold_seconds == 300


class TestAlertEntry:
    def test_construction(self):
        alert = AlertEntry(
            type="stuck_story",
            target="US-001",
            detail="Too many attempts",
            value="4",
            at=datetime.now(CST8),
        )
        assert alert.type == "stuck_story"
        assert alert.target == "US-001"
