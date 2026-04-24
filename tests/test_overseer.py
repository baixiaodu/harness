"""Tests for overseer detectors — stuck stories, spinning, memory, timeouts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from lib.overseer import (
    add_alert,
    detect_memory_pressure,
    detect_spinning,
    detect_stuck_story,
    detect_timeout_escalation,
    init_overseer_status,
    skip_story,
)
from lib.schemas import (
    AlertEntry,
    CurrentStory,
    FailureEntry,
    HeartbeatInfo,
    SessionInfo,
    SessionState,
)

CST8 = timezone(timedelta(hours=8))
NOW = datetime.now(CST8)


def _make_state(
    status: str = "running",
    story_id: str = "US-001",
    attempt: int = 1,
    timeout: int = 900,
    failures: list[dict] | None = None,
    pending: list[str] | None = None,
) -> SessionState:
    """Helper to build a SessionState for testing."""
    return SessionState(
        project="test",
        project_dir="/tmp",
        session=SessionInfo(
            id="test-sess",
            started_at=NOW,
            tool="claude",
            tmux_session="ralph-test",
            max_iterations=10,
            current_iteration=1,
            last_iteration_end=NOW,
            last_exit_code=0,
            status=status,  # type: ignore[arg-type]
        ),
        current_story=CurrentStory(
            id=story_id,
            title="Test story",
            attempt_number=attempt,
            started_at=NOW,
            timeout_seconds=timeout,
        ),
        pending_stories=pending or [story_id, "US-002"],
        failure_history=[
            FailureEntry(**f) if isinstance(f, dict) else f
            for f in (failures or [])
        ],
        heart_beat=HeartbeatInfo(last_write=NOW),
    )


class TestDetectStuckStory:
    def test_no_failures_no_alert(self):
        state = _make_state()
        alert = detect_stuck_story(state, None)
        assert alert is None

    def test_max_attempts_trigger(self):
        """4 failures on same story should trigger stuck_story alert."""
        state = _make_state(
            failures=[
                {"story_id": "US-001", "attempt_number": 1, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
                {"story_id": "US-001", "attempt_number": 2, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
                {"story_id": "US-001", "attempt_number": 3, "exit_code": 1,
                 "failure_type": "crash", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
                {"story_id": "US-001", "attempt_number": 4, "exit_code": 1,
                 "failure_type": "crash", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
            ]
        )
        alert = detect_stuck_story(state, None)
        assert alert is not None
        assert alert.type == "stuck_story"
        assert alert.target == "US-001"

    def test_max_timeout_trigger(self):
        """2 timeouts on same story should trigger story_too_large alert."""
        state = _make_state(
            failures=[
                {"story_id": "US-001", "attempt_number": 1, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
                {"story_id": "US-001", "attempt_number": 2, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
            ]
        )
        alert = detect_stuck_story(state, None, max_timeout_per_story=2)
        assert alert is not None
        assert alert.type == "story_too_large"

    def test_no_current_story(self):
        """No current story should return None."""
        state = _make_state(story_id="")
        alert = detect_stuck_story(state, None)
        assert alert is None


class TestDetectSpinning:
    def test_no_spin_on_first_iteration(self):
        """First iteration with no prior data should not spin."""
        state = _make_state()
        alert, count = detect_spinning(state, prev_pending_count=999, spin_count=0)
        assert alert is None
        assert count == 0

    def test_spin_detected(self):
        """Same pending count after exit 0 should increment spin."""
        state = _make_state(pending=["US-001", "US-002"])
        alert, count = detect_spinning(state, prev_pending_count=2, spin_count=2)
        assert alert is not None
        assert alert.type == "spinning"
        assert count == 3

    def test_spin_resets_on_progress(self):
        """When pending count decreases, spin resets."""
        state = _make_state(pending=["US-001"])
        alert, count = detect_spinning(state, prev_pending_count=2, spin_count=2)
        assert alert is None
        assert count == 0


class TestDetectTimeoutEscalation:
    def test_no_timeout_no_alert(self):
        state = _make_state()
        alert = detect_timeout_escalation(state)
        assert alert is None

    def test_first_timeout_escalation(self):
        """First timeout should trigger escalation."""
        state = _make_state(
            timeout=900,
            failures=[
                {"story_id": "US-001", "attempt_number": 1, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
            ]
        )
        alert = detect_timeout_escalation(state)
        assert alert is not None
        assert alert.type == "timeout_escalation"
        # 900 + 450 = 1350
        assert alert.value == "1350"

    def test_escalation_capped_at_3600(self):
        """Timeout should not exceed 3600."""
        state = _make_state(
            timeout=3000,
            failures=[
                {"story_id": "US-001", "attempt_number": 1, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
            ]
        )
        alert = detect_timeout_escalation(state)
        assert alert is not None
        assert int(alert.value) == 3600  # capped

    def test_multiple_timeouts_no_extra_alert(self):
        """Only first timeout triggers escalation."""
        state = _make_state(
            failures=[
                {"story_id": "US-001", "attempt_number": 1, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
                {"story_id": "US-001", "attempt_number": 2, "exit_code": 124,
                 "failure_type": "timeout", "timestamp": NOW, "diagnosis": "",
                 "recovery_action": "pending"},
            ]
        )
        alert = detect_timeout_escalation(state)
        assert alert is None  # Only first timeout triggers


class TestDetectMemoryPressure:
    def test_returns_tuple(self):
        """Should always return (alert_or_none, free_mb)."""
        alert, free_mb = detect_memory_pressure()
        # On any system, should at least not crash
        assert isinstance(free_mb, int) or isinstance(free_mb, float)


class TestSkipStory:
    def test_skip_story_in_prd(self, tmp_path):
        """skip_story should mark story skipped in prd.json."""
        import json
        prd_path = tmp_path / "prd.json"
        prd_path.write_text(json.dumps({
            "userStories": [
                {"id": "US-001", "passes": False},
                {"id": "US-002", "passes": False},
            ]
        }), encoding="utf-8")

        skip_story("US-001", prd_path, "Too many failures")

        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        assert prd["userStories"][0]["skipped"] is True
        assert prd["userStories"][0]["passes"] is True
        assert "Too many failures" in prd["userStories"][0]["skipReason"]


class TestOverseerStatus:
    def test_init_status(self, tmp_path):
        """Initialize overseer status file."""
        status_path = tmp_path / "overseer-status.json"
        status = init_overseer_status(status_path, "test-project", auto_heal=True)
        assert status.project == "test-project"
        assert status.auto_heal is True
        assert status.health == "unknown"
        assert status_path.exists()

    def test_add_alert_dedup(self, tmp_path):
        """Adding same alert twice should deduplicate."""
        status_path = tmp_path / "overseer-status.json"
        init_overseer_status(status_path, "test")
        alert = AlertEntry(
            type="stuck_story", target="US-001",
            detail="test", value="1",
            at=datetime.now(CST8),
        )
        add_alert(status_path, alert)
        add_alert(status_path, alert)  # Same alert again
        from lib.schemas import OverseerStatus
        status = OverseerStatus.from_file(status_path)
        assert len(status.alerts) == 1  # Deduplicated

    def test_add_alert_different_not_deduped(self, tmp_path):
        """Different alerts should both be stored."""
        status_path = tmp_path / "overseer-status.json"
        init_overseer_status(status_path, "test")
        now = datetime.now(CST8)
        add_alert(status_path, AlertEntry(
            type="stuck_story", target="US-001",
            detail="test1", value="1", at=now,
        ))
        add_alert(status_path, AlertEntry(
            type="stuck_story", target="US-002",
            detail="test2", value="1", at=now,
        ))
        from lib.schemas import OverseerStatus
        status = OverseerStatus.from_file(status_path)
        assert len(status.alerts) == 2  # Different targets
