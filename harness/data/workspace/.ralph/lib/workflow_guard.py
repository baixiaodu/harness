"""Workflow guards — enforce strict sequential story execution and session rules.

All functions are pure (no side effects) and return (ok, detail) tuples so
callers can decide whether to raise, log, or halt.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from lib import schemas
from lib.state import load_state


# ---------------------------------------------------------------------------
# State machine for session status transitions
# ---------------------------------------------------------------------------

_VALID_TRANSITIONS: dict[str, set[str]] = {
    "ready": {"running"},
    "running": {
        "complete",
        "recovering",
        "stopped",
        "stopped_max_iterations",
        "stopped_all_skipped",
        "stopped_empty_run",
        "stopped_memory_starvation",
        "stopped_death_loop",
        "timed_out",
        "crashed",
        "needs_review",
        "paused_by_user",
        "stopped_graceful",
    },
    "recovering": {
        "running", "complete", "needs_review", "stopped_max_iterations",
        "stopped", "paused_by_user", "stopped_graceful",
    },
    "paused_by_user": {"running", "stopped_graceful", "unrecoverable"},
    "stopped_graceful": set(),
    "complete": set(),
    "needs_review": set(),
    "stopped_max_iterations": set(),
    "stopped_all_skipped": set(),
    "stopped_empty_run": set(),
    "stopped_memory_starvation": set(),
    "stopped_death_loop": set(),
    "timed_out": set(),
    "crashed": set(),
    "stopped": set(),
    "unrecoverable": set(),
}

# Any status starting with "stopped_" is terminal
_TERMINAL_PREFIX = "stopped_"


def is_terminal_status(status: str) -> bool:
    return status in _VALID_TRANSITIONS and not _VALID_TRANSITIONS[status]


def validate_state_transition(old_status: str, new_status: str) -> tuple[bool, str]:
    """Return (ok, reason) for a proposed session status transition."""
    if old_status == new_status:
        return True, ""

    allowed = _VALID_TRANSITIONS.get(old_status)
    if allowed is None:
        return False, f"Unknown current status: {old_status}"

    if new_status in allowed:
        return True, ""

    # Wildcard: any stopped_* status is terminal
    if old_status.startswith(_TERMINAL_PREFIX):
        return False, f"Terminal status {old_status} cannot transition to {new_status}"

    return False, f"Illegal state transition: {old_status} → {new_status}"


# ---------------------------------------------------------------------------
# PRD story order validation
# ---------------------------------------------------------------------------


def validate_story_order(prd_path: Path) -> tuple[bool, str, str | None]:
    """Check that `passes: true` stories form a contiguous prefix (no gaps).

    Returns:
        (ok, first_pending_id, violation_reason)
        - ok: True if order is valid
        - first_pending_id: ID of the first story with passes==false, or "" if all done
        - violation_reason: Human-readable description if ok==False, else None
    """
    if not prd_path.exists():
        return False, "", f"PRD file not found: {prd_path}"

    try:
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, "", f"Invalid JSON in PRD: {e}"

    stories = prd.get("userStories", [])
    if not stories:
        return True, "", None

    first_pending: str = ""
    violation: str | None = None

    for i, story in enumerate(stories):
        sid = story.get("id", f"index-{i}")
        passes = story.get("passes", False)

        if passes is False and not first_pending:
            first_pending = sid

        if passes is True and first_pending:
            violation = (
                f"Story order violation: {sid} is marked complete "
                f"while {first_pending} is still pending"
            )
            return False, first_pending, violation

    return True, first_pending, None


def enforce_sequential_execution(
    prd_path: Path, current_story_id: str
) -> tuple[bool, str | None]:
    """Verify current_story_id is the first pending story.

    Returns:
        (ok, violation_reason)
    """
    ok, first_pending, violation = validate_story_order(prd_path)
    if not ok:
        return False, violation

    if not first_pending:
        # All stories complete — nothing to enforce
        return True, None

    if current_story_id != first_pending:
        return (
            False,
            (
                f"Sequential execution violation: expected to work on "
                f"{first_pending} but session is on {current_story_id}"
            ),
        )

    return True, None


# ---------------------------------------------------------------------------
# Session start validation
# ---------------------------------------------------------------------------


def validate_session_can_start(state_path: Path) -> tuple[bool, str | None]:
    """Check whether a new Ralph session can be started.

    Returns:
        (ok, reason)
    """
    if not state_path.exists():
        return True, None

    try:
        state = load_state(state_path)
    except Exception as e:
        # Corrupt state — allow overwrite
        return True, None

    status = state.session.status
    started_at = state.session.started_at

    if status == "running":
        started_str = started_at.strftime("%Y-%m-%d %H:%M:%S") if isinstance(started_at, datetime) else str(started_at)
        return (
            False,
            f"Session already running (started at {started_str}, status={status}). "
            f"Stop the current session before starting a new one.",
        )

    if status == "recovering":
        return (
            False,
            f"Session is in recovery mode (status={status}). "
            f"Resolve recovery or reset state before starting.",
        )

    if status == "needs_review":
        return (
            False,
            f"Session needs review (status={status}). "
            f"Review skipped stories in prd.json or reset state before starting.",
        )

    return True, None
