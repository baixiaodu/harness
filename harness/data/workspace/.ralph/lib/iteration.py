"""Per-iteration logic — story detection, counter management, timeout resolution.

Consolidates the scattered Bash logic that currently lives across
ralph.sh:499-604, ralph-loop-handlers.sh, and ralph.sh:796-838.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from lib.schemas import (
    CounterState,
    DeathLoopCheck,
    PauseCheckResult,
    StoryCompletionResult,
    TimeoutResolution,
)


# ---------------------------------------------------------------------------
# Timeout resolution
# ---------------------------------------------------------------------------

_SCAFFOLD_KEYWORDS = re.compile(
    r"初始化|init|scaffold|骨架|npm install|migrate|migration|prisma|"
    r"nestjs|vue|vite|webpack|esbuild|eslint|prettier",
    re.IGNORECASE,
)


def resolve_timeout(
    prd_file: Path,
    story_id: str,
    story_title: str,
    default_timeout: int = 900,
    long_timeout: int = 1200,
) -> TimeoutResolution:
    """Calculate per-story timeout.

    Priority: per-story .timeout field > scaffold/auto-detect > US-FINAL > default
    """
    original = default_timeout
    timeout = default_timeout
    reason = "default"

    # Per-story .timeout field
    if story_id and prd_file.exists():
        try:
            data = json.loads(prd_file.read_text(encoding="utf-8"))
            for story in data.get("userStories", []):
                if story.get("id") == story_id:
                    story_timeout = story.get("timeout", 0)
                    if isinstance(story_timeout, (int, float)) and story_timeout > 0:
                        timeout = int(story_timeout)
                        reason = "per_story"
                    break
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass

    # Scaffold/init auto-detection (only if still at default)
    if timeout <= default_timeout and story_title:
        if _SCAFFOLD_KEYWORDS.search(story_title):
            timeout = 1800
            reason = "scaffold_detected"

    # US-FINAL always gets extended timeout
    if story_id and story_id.startswith("US-FINAL"):
        timeout = long_timeout
        reason = "us_final"

    return TimeoutResolution(
        timeout_seconds=timeout,
        reason=reason,
        original_timeout=original,
    )


# ---------------------------------------------------------------------------
# Story completion detection
# ---------------------------------------------------------------------------


def detect_story_completions(
    prd_file: Path,
    before_completed_ids: list[str],
) -> StoryCompletionResult:
    """Compare before/after passes:true story IDs to find newly completed stories."""
    try:
        data = json.loads(prd_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return StoryCompletionResult(
            before_completed_ids=before_completed_ids,
        )

    after_ids = [
        s["id"]
        for s in data.get("userStories", [])
        if s.get("passes", False)
    ]

    before_set = set(before_completed_ids)
    newly = [sid for sid in after_ids if sid not in before_set]

    return StoryCompletionResult(
        newly_completed=newly,
        has_new_completions=len(newly) > 0,
        before_completed_ids=before_completed_ids,
        after_completed_ids=after_ids,
    )


# ---------------------------------------------------------------------------
# Counter management
# ---------------------------------------------------------------------------


def update_counter_on_success(counters: CounterState) -> CounterState:
    """Reset failure counters on successful iteration."""
    return CounterState(
        consecutive_timeouts=0,
        consecutive_idle=0,
        consecutive_no_changes=0,
        consecutive_identical_error=0,
        pause_cycles=counters.pause_cycles,
    )


def update_counter_on_timeout(
    counters: CounterState,
    max_consecutive: int = 3,
) -> tuple[CounterState, bool]:
    """Increment timeout counter, return (updated_counters, should_halt)."""
    new_val = counters.consecutive_timeouts + 1
    should_halt = new_val >= max_consecutive
    return (
        CounterState(
            consecutive_timeouts=new_val,
            consecutive_idle=counters.consecutive_idle,
            consecutive_no_changes=counters.consecutive_no_changes,
            consecutive_identical_error=counters.consecutive_identical_error,
            pause_cycles=counters.pause_cycles,
        ),
        should_halt,
    )


def update_counter_on_idle(
    counters: CounterState,
    exit_code: int,
    duration: int,
    idle_threshold: int = 60,
    max_consecutive: int = 3,
) -> tuple[CounterState, bool]:
    """Increment idle counter, return (updated_counters, should_recover)."""
    if exit_code == 0 and duration < idle_threshold:
        new_val = counters.consecutive_idle + 1
        should_recover = new_val >= max_consecutive
    else:
        new_val = 0
        should_recover = False

    return (
        CounterState(
            consecutive_timeouts=counters.consecutive_timeouts,
            consecutive_idle=new_val,
            consecutive_no_changes=counters.consecutive_no_changes,
            consecutive_identical_error=counters.consecutive_identical_error,
            pause_cycles=counters.pause_cycles,
        ),
        should_recover,
    )


# ---------------------------------------------------------------------------
# Death-loop detection
# ---------------------------------------------------------------------------


def check_death_loop(
    exit_code: int,
    output: str,
    last_error_hash_file: Path | None = None,
    max_consecutive: int = 3,
) -> tuple[DeathLoopCheck, str]:
    """Hash exit_code + last output lines, compare with previous.

    Returns (death_loop_check, new_hash).
    """
    # Build error signature from exit_code + last 3 non-empty lines
    lines = [l for l in output.splitlines() if l.strip()][-3:]
    sig_input = f"{exit_code}|" + "|".join(lines)
    new_hash = hashlib.md5(sig_input.encode()).hexdigest()[:10]

    prev_hash = ""
    if last_error_hash_file and last_error_hash_file.exists():
        try:
            prev_hash = last_error_hash_file.read_text(encoding="utf-8").strip()
        except Exception:
            pass

    is_death_loop = False
    if prev_hash and prev_hash == new_hash:
        consecutive = 2  # at least this one + the previous
    else:
        consecutive = 1

    # Write new hash to file
    if last_error_hash_file:
        try:
            last_error_hash_file.write_text(new_hash, encoding="utf-8")
        except Exception:
            pass

    # To properly track consecutive, we'd need the counter from session state.
    # For now, delegate the final check to the caller using CounterState.
    return (
        DeathLoopCheck(
            is_death_loop=is_death_loop,
            error_signature=new_hash,
            consecutive_identical=consecutive,
            max_allowed=max_consecutive,
        ),
        new_hash,
    )


# ---------------------------------------------------------------------------
# Pause/resume logic
# ---------------------------------------------------------------------------


def check_pause_state(
    runtime_dir: Path,
    free_mb: int,
    pause_cycles: int,
    max_pause_cycles: int = 10,
    resume_threshold_mb: int = 300,
) -> PauseCheckResult:
    """Check .pause file + memory levels to determine pause/halt/resume."""
    pause_file = runtime_dir / "state" / ".pause"

    if not pause_file.exists():
        # Check if we should create a pause marker
        if 0 < free_mb < 200:
            return PauseCheckResult(
                should_pause=True,
                should_halt=False,
                reason=f"memory_pressure — {free_mb}MB free (below 200MB)",
                free_mb=free_mb,
                pause_cycles=pause_cycles,
                max_pause_cycles=max_pause_cycles,
            )
        return PauseCheckResult(
            should_pause=False,
            should_halt=False,
            free_mb=free_mb,
            pause_cycles=pause_cycles,
        )

    # .pause file exists — check if we can resume
    if free_mb >= resume_threshold_mb:
        return PauseCheckResult(
            should_pause=False,
            should_halt=False,
            reason=f"Memory recovered to {free_mb}MB — clearing .pause",
            free_mb=free_mb,
            pause_cycles=0,
        )

    # Still under pressure
    new_cycles = pause_cycles + 1
    if new_cycles >= max_pause_cycles:
        return PauseCheckResult(
            should_pause=True,
            should_halt=True,
            reason=f"{new_cycles} consecutive pauses ({new_cycles * 30}s) — halting",
            free_mb=free_mb,
            pause_cycles=new_cycles,
            max_pause_cycles=max_pause_cycles,
        )

    return PauseCheckResult(
        should_pause=True,
        should_halt=False,
        reason=f"Memory pressure: {free_mb}MB free",
        free_mb=free_mb,
        pause_cycles=new_cycles,
    )


# ---------------------------------------------------------------------------
# Post-recovery verification
# ---------------------------------------------------------------------------


def check_post_recovery(
    state_file: Path,
    prd_file: Path | None = None,
    max_failures: int = 4,
) -> dict[str, Any]:
    """If resuming from 'recovering', check if story kept failing.

    Returns: {"should_skip": bool, "story_id": str, "failure_count": int}
    """
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return {"should_skip": False, "story_id": "", "failure_count": 0}

    status = data.get("session", {}).get("status", "")
    if status != "recovering":
        return {"should_skip": False, "story_id": "", "failure_count": 0}

    story_id = data.get("currentStory", {}).get("id", "")
    if not story_id:
        return {"should_skip": False, "story_id": "", "failure_count": 0}

    failure_count = sum(
        1
        for f in data.get("failureHistory", [])
        if f.get("storyId") == story_id or f.get("story_id") == story_id
    )

    return {
        "should_skip": failure_count >= max_failures,
        "story_id": story_id,
        "failure_count": failure_count,
    }
