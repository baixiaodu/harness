"""Per-iteration logic — story detection, counter management, timeout resolution.

Consolidates the scattered Bash logic that currently lives across
ralph.sh:499-604, ralph-loop-handlers.sh, and ralph.sh:796-838.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from lib.schemas import (
    CounterState,
    DeathLoopCheck,
    EntropyTrend,
    PauseCheckResult,
    StoryCompletionResult,
    TimeoutResolution,
)


# ---------------------------------------------------------------------------
# Error pattern extraction for stable death-loop detection
# ---------------------------------------------------------------------------

# Common error patterns that indicate the root cause regardless of
# timestamps, PIDs, or file paths (which create hash noise)
_ERROR_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("import_error", re.compile(r"(?:ModuleNotFoundError|ImportError).*")),
    ("syntax_error", re.compile(r"(?:SyntaxError|ParseError).*")),
    ("type_error", re.compile(r"(?:TypeError|ArgumentError).*")),
    ("port_in_use", re.compile(r"(?:EADDRINUSE|port.*already.*in\s*use|listen\s+EADDRINUSE).*", re.I)),
    ("permission_denied", re.compile(r"(?:EACCES|PermissionError|permission\s+denied).*", re.I)),
    ("file_not_found", re.compile(r"(?:FileNotFoundError|ENOENT).*")),
    ("assertion_failed", re.compile(r"(?:AssertionError|assert\s+failed).*", re.I)),
    ("undefined_reference", re.compile(r"(?:ReferenceError|undefined|is\s+not\s+defined).*", re.I)),
    ("missing_dependency", re.compile(r"(?:cannot\s+find|not\s+found|missing).*", re.I)),
    ("build_failure", re.compile(r"(?:BuildError|CompilationError|failed\s+to\s+compile).*", re.I)),
    ("timeout_error", re.compile(r"(?:TimeoutError|timed\s+out).*", re.I)),
    ("memory_error", re.compile(r"(?:MemoryError|out\s+of\s+memory|OOM).*", re.I)),
    ("network_error", re.compile(r"(?:ConnectionError|NetworkError|ECONNREFUSED).*", re.I)),
]


def _extract_error_signature(exit_code: int, output: str) -> str:
    """Extract a stable error signature from output.

    Uses structured error patterns instead of raw text to avoid
    hash drift from timestamps, PIDs, and random IDs.
    """
    if not output:
        return f"{exit_code}|no_output"

    lines = output.splitlines()
    matched_patterns: list[str] = []

    for line in lines:
        line_lower = line.lower()
        for pattern_name, pattern in _ERROR_PATTERNS:
            if pattern.search(line):
                matched_patterns.append(pattern_name)

    if matched_patterns:
        # Deduplicate while preserving order
        seen: set[str] = set()
        unique = [p for p in matched_patterns if not (p in seen or seen.add(p))]
        return f"{exit_code}|" + "|".join(unique)

    # Fallback: hash denoised last 3 non-empty lines to avoid drift from
    # timestamps, PIDs, memory addresses, UUIDs, and temp paths.
    _NOISE_PATTERNS: list[re.Pattern[str]] = [
        re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"),
        re.compile(r"\d{2}:\d{2}:\d{2}(?:\.\d+)?"),
        re.compile(r"0x[0-9a-fA-F]+"),
        re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
        re.compile(r"\b[0-9a-fA-F]{16,}\b"),
        re.compile(r"\b\d{5,}\b"),
        re.compile(r"/tmp/[^/\s]+"),
        re.compile(r"/var/tmp/[^/\s]+"),
    ]

    def _denoise(line: str) -> str:
        for pat in _NOISE_PATTERNS:
            line = pat.sub("", line)
        return line.strip()

    last_lines = [_denoise(l) for l in lines if l.strip()][-3:]
    last_lines = [l for l in last_lines if l]  # drop fully-empty after denoise
    if not last_lines:
        return f"{exit_code}|fallback|empty"
    return f"{exit_code}|fallback|" + hashlib.md5(
        ("|".join(last_lines)).encode()
    ).hexdigest()[:10]


# ---------------------------------------------------------------------------
# Timeout resolution
# ---------------------------------------------------------------------------


def _compute_complexity_score(
    prd_file: Path,
    story_id: str,
    runtime_dir: Path,
) -> float:
    """Compute a complexity score (0.0 to 2.0) for a story.

    Factors: AC count, description length, historical duration for similar stories.
    """
    score = 1.0

    if not story_id or not prd_file.exists():
        return score

    try:
        data = json.loads(prd_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return score

    for story in data.get("userStories", []):
        if story.get("id") == story_id:
            ac_count = len(story.get("acceptanceCriteria", []))
            desc_len = len(story.get("description", ""))

            if ac_count > 10:
                score += 1.0
            elif ac_count > 5:
                score += 0.5

            if desc_len > 500:
                score += 0.3

            break

    # Historical duration adjustment
    avg_duration = _avg_duration_for_similar_stories(runtime_dir, ac_count if 'ac_count' in dir() else 0)
    if avg_duration and avg_duration > 900:
        score += 0.3

    return min(score, 2.0)


def _avg_duration_for_similar_stories(
    runtime_dir: Path,
    ac_count: int,
) -> int | None:
    """Look up average duration from context-history for similar stories."""
    history_path = runtime_dir / "diagnostics" / "context-history.jsonl"
    if not history_path.exists():
        return None

    durations: list[int] = []
    try:
        lines = history_path.read_text(encoding="utf-8").strip().splitlines()
        for line in lines[-100:]:  # last 100 entries
            try:
                entry = json.loads(line)
                dur = entry.get("duration_seconds", 0)
                if dur > 0:
                    durations.append(dur)
            except json.JSONDecodeError:
                continue
    except OSError:
        return None

    if len(durations) < 3:
        return None

    return int(sum(durations) / len(durations))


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
    runtime_dir: Path | None = None,
    counters: dict | None = None,
) -> TimeoutResolution:
    """Calculate per-story timeout.

    Priority: per-story .timeout field > complexity > scaffold/auto-detect > US-FINAL > default
    """
    original = default_timeout
    timeout = default_timeout
    reason = "default"
    complexity_score = 0.0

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

    # Complexity-based adjustment (before scaffold detection)
    adaptive = os.environ.get("RALPH_ADAPTIVE_TIMEOUT", "true").lower() not in ("false", "0", "no")
    if adaptive and runtime_dir and timeout <= default_timeout:
        complexity_score = _compute_complexity_score(prd_file, story_id, runtime_dir)
        if complexity_score > 1.5:
            timeout = int(default_timeout * 1.5)
            reason = "high_complexity"
        elif complexity_score < 0.5:
            timeout = int(default_timeout * 0.7)
            reason = "low_complexity"
        timeout = min(timeout, default_timeout * 2)

    # Scaffold/init auto-detection (only if still at default)
    if timeout <= default_timeout and story_title:
        if _SCAFFOLD_KEYWORDS.search(story_title):
            timeout = 1800
            reason = "scaffold_detected"

    # US-FINAL always gets extended timeout
    if story_id and story_id.startswith("US-FINAL"):
        timeout = long_timeout
        reason = "us_final"

    # Entropy trend adjustment
    if counters and os.environ.get("RALPH_ENTROPY_TREND", "true").lower() not in ("false", "0", "no"):
        trend = compute_entropy_trend(counters)
        if trend.direction == "converging" and trend.confidence > 0.3:
            timeout = int(timeout * 1.2)
            reason = reason + "+converging" if reason != "default" else "converging_trend"
        elif trend.direction == "diverging" and trend.confidence > 0.3:
            timeout = int(timeout * 0.8)
            reason = reason + "+diverging" if reason != "default" else "diverging_trend"

    return TimeoutResolution(
        timeout_seconds=timeout,
        reason=reason,
        original_timeout=original,
        complexity_score=complexity_score,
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


def _is_converging(durations: list[int]) -> tuple[str, float]:
    """Determine if durations show converging (increasing) or diverging trend."""
    if len(durations) < 3:
        return ("stable", 0.0)
    mid = len(durations) // 2
    first_avg = sum(durations[:mid]) / mid
    second_avg = sum(durations[mid:]) / (len(durations) - mid)
    if first_avg == 0:
        return ("stable", 0.0)
    ratio = second_avg / first_avg
    if ratio > 1.2:
        return ("converging", min((ratio - 1.0) * 2, 1.0))
    elif ratio < 0.8:
        return ("diverging", min((1.0 - ratio) * 2, 1.0))
    return ("stable", abs(ratio - 1.0))


def compute_entropy_trend(counters: CounterState | dict) -> EntropyTrend:
    """Compute overall entropy trend from counter state."""
    if isinstance(counters, dict):
        counters = CounterState.model_validate(counters)

    if os.environ.get("RALPH_ENTROPY_TREND", "true").lower() in ("false", "0", "no"):
        return EntropyTrend(direction="stable", confidence=0.0)

    t_dir, t_conf = _is_converging(counters.timeout_durations)
    i_dir, i_conf = _is_converging(counters.idle_durations)

    if t_conf > i_conf:
        return EntropyTrend(direction=t_dir, confidence=t_conf)
    if i_conf > 0:
        weight = 0.7
        return EntropyTrend(direction=i_dir, confidence=i_conf * weight)
    return EntropyTrend(direction="stable", confidence=0.0)


def update_counter_on_success(counters: CounterState) -> CounterState:
    """Reset failure counters on successful iteration."""
    return CounterState(
        consecutive_timeouts=0,
        consecutive_idle=0,
        consecutive_no_changes=0,
        consecutive_identical_error=0,
        consecutive_api_errors=0,
        pause_cycles=counters.pause_cycles,
    )


def update_counter_on_timeout(
    counters: CounterState,
    max_consecutive: int = 3,
    duration: int = 0,
) -> tuple[CounterState, bool]:
    """Increment timeout counter, record duration for trend analysis."""
    new_val = counters.consecutive_timeouts + 1
    should_halt = new_val >= max_consecutive

    timeout_durations = list(counters.timeout_durations[-4:])
    if duration > 0:
        timeout_durations.append(duration)

    return (
        CounterState(
            consecutive_timeouts=new_val,
            consecutive_idle=counters.consecutive_idle,
            consecutive_no_changes=counters.consecutive_no_changes,
            consecutive_identical_error=counters.consecutive_identical_error,
            consecutive_api_errors=counters.consecutive_api_errors,
            pause_cycles=counters.pause_cycles,
            timeout_durations=timeout_durations,
            idle_durations=counters.idle_durations,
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
    """Increment idle counter, record duration for trend analysis."""
    if exit_code == 0 and duration < idle_threshold:
        new_val = counters.consecutive_idle + 1
        should_recover = new_val >= max_consecutive
    else:
        new_val = 0
        should_recover = False

    idle_durations = list(counters.idle_durations[-4:])
    if exit_code == 0 and duration > 0:
        idle_durations.append(duration)

    return (
        CounterState(
            consecutive_timeouts=counters.consecutive_timeouts,
            consecutive_idle=new_val,
            consecutive_no_changes=counters.consecutive_no_changes,
            consecutive_identical_error=counters.consecutive_identical_error,
            consecutive_api_errors=counters.consecutive_api_errors,
            pause_cycles=counters.pause_cycles,
            timeout_durations=counters.timeout_durations,
            idle_durations=idle_durations,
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
    """Extract stable error signature, compare with previous.

    Uses structured error patterns (import_error, syntax_error, etc.)
    instead of raw output text to avoid hash drift from timestamps,
    PIDs, and random IDs.

    Returns (death_loop_check, new_hash).
    """
    new_hash = _extract_error_signature(exit_code, output)

    prev_hash = ""
    if last_error_hash_file and last_error_hash_file.exists():
        try:
            prev_hash = last_error_hash_file.read_text(encoding="utf-8").strip()
        except Exception:
            pass

    if prev_hash and prev_hash == new_hash:
        consecutive = 2  # at least this one + the previous
    else:
        consecutive = 1

    is_death_loop = consecutive >= max_consecutive

    # Write new hash to file
    if last_error_hash_file:
        try:
            last_error_hash_file.write_text(new_hash, encoding="utf-8")
        except Exception:
            pass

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
    max_failures: int | None = None,
) -> dict[str, Any]:
    """If resuming from 'recovering', check if story kept failing.

    Returns: {"should_skip": bool, "story_id": str, "failure_count": int}
    """
    if max_failures is None:
        max_failures = int(os.environ.get("RALPH_POST_RECOVERY_MAX", "6"))
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return {"should_skip": False, "story_id": "", "failure_count": 0}

    status = data.get("session", {}).get("status", "")
    if status != "recovering":
        return {"should_skip": False, "story_id": "", "failure_count": 0}

    story_id = (data.get("currentStory") or {}).get("id", "")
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


# ---------------------------------------------------------------------------
# US-FINAL appending
# ---------------------------------------------------------------------------


def ensure_us_final(prd_path: Path, project_name: str, branch_name: str, phase_num: int = 1) -> bool:
    """Append US-FINAL story to PRD if not already present.

    Returns True if appended, False if already present.
    """
    if not prd_path or not prd_path.exists():
        return False

    try:
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return False

    stories = prd.get("userStories", [])
    us_final_id = f"US-FINAL-P{phase_num}"
    for story in stories:
        if story.get("id", "").startswith("US-FINAL"):
            return False

    us_final = {
        "id": us_final_id,
        "title": "Final: verify merge, archive, verify CI, and run browser audit",
        "description": (
            "The feature branch merge into main is handled automatically by ralph-phases.sh. "
            "Agent verifies the merge commit exists, writes MERGE_REQUEST.md, "
            "archives the Ralph run, verifies CI is green, and runs Chrome DevTools audit for web apps."
        ),
        "acceptanceCriteria": [
            "Ensure main branch exists",
            "Verify feature branch was merged into main with --no-ff (ralph-phases.sh performs the merge; agent checks git log)",
            "MERGE_REQUEST.md written",
            "Ralph run archived",
            "CI check passes",
            "If project is a web app (has package.json with dev script): start dev server, run Chrome DevTools Lighthouse audit on every route/page, save results to $RALPH_RUNTIME_DIR/audit-results.json",
        ],
        "passes": False,
        "timeout": 1800,
    }
    stories.append(us_final)
    prd["userStories"] = stories

    # Atomic write
    tmp = prd_path.with_suffix(prd_path.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(prd, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.rename(prd_path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise

    return True


# ---------------------------------------------------------------------------
# Overseer signal processing
# ---------------------------------------------------------------------------


def process_overseer_signal(
    state_path: Path,
    signal_str: str,
    prd_path: Path | None,
    counters: dict,
) -> dict[str, Any]:
    """Parse and act on overseer signal string (TYPE|STORY|DETAIL).

    Returns {"action": str, "story_id": str, "detail": str, "updated_counters": dict}.
    """
    parts = signal_str.split("|", 2)
    signal_type = parts[0] if len(parts) > 0 else ""
    story_id = parts[1] if len(parts) > 1 else ""
    detail = parts[2] if len(parts) > 2 else ""

    action = "unknown"

    if signal_type == "SKIP_STORY" and story_id:
        from lib import state as st
        st.skip_story(story_id, state_path, reason=detail or "overseer_signal", prd_path=prd_path)
        # Reset consecutive counters for the skipped story
        updated = CounterState.model_validate(counters)
        updated.consecutive_timeouts = 0
        updated.consecutive_idle = 0
        action = "skip"

    elif signal_type == "TIMEOUT_OVERRIDE" and story_id:
        from lib import state as st
        current = st.get_timeout_override(state_path, story_id)
        new_timeout = int(current * 1.5) if current and current > 0 else 1350
        new_timeout = min(new_timeout, 3600)
        st.set_timeout_override(state_path, story_id, new_timeout)
        action = "timeout_override"

    return {
        "action": action,
        "story_id": story_id,
        "detail": detail,
    }


# ---------------------------------------------------------------------------
# Session init/resume decision
# ---------------------------------------------------------------------------


def resolve_session_init(
    state_path: Path,
    project_name: str,
    project_dir: str,
    session_name: str,
    tool: str,
    max_iterations: int,
) -> dict[str, Any]:
    """Decide whether to init a fresh session or resume an existing one.

    Returns {"action": "init"|"resume"|"re_init", "phase_context": dict|None}.
    """
    from lib.schemas import SessionState

    if not state_path.exists():
        return {"action": "init", "phase_context": None}

    try:
        state = SessionState.from_file(state_path)
    except Exception:
        return {"action": "init", "phase_context": None}

    status = state.session.status

    # Resume if currently active
    if status in ("running", "recovering"):
        phase_ctx = None
        if state.phase and state.phase.get("phase_num", 0) > 0:
            phase_ctx = state.phase
        return {"action": "resume", "phase_context": phase_ctx}

    # Terminal states — re-init
    return {"action": "re_init", "phase_context": None}


# ---------------------------------------------------------------------------
# Resume status decision
# ---------------------------------------------------------------------------


def resolve_resume_status(
    state_path: Path,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Determine whether a session should be resumed.

    Returns {"action": "resume"|"skip"|"complete"|"stopped", "detail": str}.
    """
    from lib.schemas import SessionState

    if not state_path.exists():
        return {"action": "skip", "detail": "no state file"}

    try:
        state = SessionState.from_file(state_path)
    except Exception:
        return {"action": "skip", "detail": "state file corrupt"}

    status = state.session.status

    if status in ("running", "recovering", "paused_by_user"):
        return {"action": "resume", "detail": status}

    if status == "complete":
        return {"action": "complete", "detail": status}

    if status in ("ready",):
        return {"action": "skip", "detail": status}

    if status == "needs_review":
        return {"action": "stopped", "detail": "session needs review before resume"}

    if status.startswith("stopped_") or status in ("unrecoverable", "timed_out", "crashed"):
        return {"action": "stopped", "detail": status}

    # Unknown/corrupted status — stop, do not resume
    return {"action": "stopped", "detail": f"unknown status: {status}"}
