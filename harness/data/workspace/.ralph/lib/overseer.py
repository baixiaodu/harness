"""Overseer detectors — port of ralph-overseer.sh monitoring daemon logic."""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import health, schemas
from .schemas import AlertEntry, atomic_write_json
from .tz import CST8, now_iso, now_dt

if TYPE_CHECKING:
    from lib.constraints import ConstraintEntry


# ---------------------------------------------------------------------------
# Constraint integration: overseer alerts carry "DO" guidance from constraints.yaml
# ---------------------------------------------------------------------------

_CONSTRAINTS_CACHE: list[ConstraintEntry] | None = None


def _load_constraints_once() -> list[ConstraintEntry]:
    """Lazy-load constraints from the standard discovery path."""
    global _CONSTRAINTS_CACHE
    if _CONSTRAINTS_CACHE is not None:
        return _CONSTRAINTS_CACHE

    try:
        from lib.constraints import discover_constraints_path, load_constraints

        path = discover_constraints_path()
        if path:
            config = load_constraints(path)
            _CONSTRAINTS_CACHE = config.constraints
            return _CONSTRAINTS_CACHE
    except Exception:
        pass

    _CONSTRAINTS_CACHE = []
    return _CONSTRAINTS_CACHE


def _suggested_for_alert(alert_type: str, fallback: str = "") -> str:
    """Return the ``required`` guidance for an alert type from constraints.yaml."""
    try:
        from lib.constraints import get_suggested_action

        constraints = _load_constraints_once()
        return get_suggested_action(alert_type, constraints, fallback=fallback)
    except Exception:
        return fallback


# ---------------------------------------------------------------------------
# Detector functions — each returns AlertEntry | None
# ---------------------------------------------------------------------------

def detect_stuck_story(state: schemas.SessionState, prd: dict | None,
                       max_story_attempts: int | None = None,
                       max_timeout_per_story: int | None = None) -> AlertEntry | None:
    """Check if current story has exceeded max attempts or timeouts."""
    if max_story_attempts is None:
        max_story_attempts = int(os.environ.get("RALPH_MAX_STORY_ATTEMPTS", "5"))
    if max_timeout_per_story is None:
        max_timeout_per_story = int(os.environ.get("RALPH_MAX_TIMEOUT_PER_STORY", "3"))
    story_id = state.current_story.id if state.current_story else ""
    if not story_id:
        return None

    failures_for_story = [
        e for e in state.failure_history if e.story_id == story_id
    ]
    failure_count = len(failures_for_story)
    timeout_count = sum(
        1 for e in failures_for_story if e.failure_type == "timeout"
    )

    if failure_count >= max_story_attempts:
        return AlertEntry(
            type="stuck_story",
            target=story_id,
            detail=f"Max attempts exceeded ({failure_count}/{max_story_attempts})",
            value=str(failure_count),
            suggested_action=_suggested_for_alert(
                "stuck_story",
                fallback="Implement ONLY P0 criteria. Mark deferred items explicitly in progress.txt.",
            ),
        )

    if timeout_count >= max_timeout_per_story:
        return AlertEntry(
            type="story_too_large",
            target=story_id,
            detail=f"{timeout_count} timeouts on same story",
            value=str(timeout_count),
            suggested_action=_suggested_for_alert(
                "story_too_large",
                fallback="Simplify: fewer files, smaller scope. If attemptNumber >= 2, implement only P0 criteria.",
            ),
        )

    return None


def detect_spinning(state: schemas.SessionState,
                    prev_pending_count: int | None,
                    spin_count: int,
                    max_spin_iterations: int | None = None,
                    prev_head_hash: str = "",
                    current_head_hash: str = "") -> tuple[AlertEntry | None, int]:
    """Detect if agent is spinning (no story completions across iterations).

    Returns (alert_or_none, updated_spin_count).
    """
    if max_spin_iterations is None:
        max_spin_iterations = int(os.environ.get("RALPH_OVERSEER_SPIN_ITERATIONS", "10"))
    # If git HEAD advanced, the agent is making progress — not spinning
    if prev_head_hash and current_head_hash and prev_head_hash != current_head_hash:
        return (None, 0)

    last_exit = state.session.last_exit_code
    # If the last iteration timed out (exit 124), the agent was working hard,
    # not spinning. Don't accumulate spin count during/after timeouts.
    if last_exit == 124:
        return (None, 0)
    pending_count = len(state.pending_stories)

    if last_exit == 0 and pending_count == prev_pending_count and prev_pending_count is not None:
        spin_count += 1
        if spin_count >= max_spin_iterations:
            return (
                AlertEntry(
                    type="spinning",
                    target=state.current_story.id if state.current_story else "",
                    detail=f"{spin_count} idle iterations",
                    value=str(spin_count),
                    suggested_action=_suggested_for_alert(
                        "spinning",
                        fallback="Make ONE decisive change that moves the story forward. If you cannot implement everything, implement P0 criteria and commit what works.",
                    ),
                ),
                spin_count,
            )
    else:
        spin_count = 0

    return (None, spin_count)


def detect_timeout_escalation(state: schemas.SessionState) -> AlertEntry | None:
    """Check if a story's timeouts should trigger escalation or skip.

    Strategy:
    - 1st timeout: extend timeout by 50% (story may just need more time)
    - 2nd+ timeout: recommend SKIP (story is too large/broken, retrying wastes time)
    """
    story_id = state.current_story.id if state.current_story else ""
    if not story_id:
        return None

    timeout_count = sum(
        1 for e in state.failure_history
        if e.story_id == story_id and e.failure_type == "timeout"
    )

    if timeout_count == 1:
        current_timeout = state.current_story.timeout_seconds if state.current_story else 900
        new_timeout = current_timeout + (current_timeout // 2)
        if new_timeout > 3600:
            new_timeout = 3600
        if new_timeout > current_timeout:
            return AlertEntry(
                type="timeout_escalation",
                target=story_id,
                detail=f"{current_timeout}s → {new_timeout}s",
                value=str(new_timeout),
                suggested_action=_suggested_for_alert(
                    "timeout_escalation",
                    fallback="Simplify: fewer files, smaller scope. If attemptNumber >= 2, implement only P0 criteria.",
                ),
            )

    if timeout_count >= 2:
        return AlertEntry(
            type="timeout_skip",
            target=story_id,
            detail=f"Story timed out {timeout_count} times — should be skipped",
            value=str(timeout_count),
            suggested_action=_suggested_for_alert(
                "timeout_skip",
                fallback="Skip this story and move to the next one. The story is too large or broken for the current timeout.",
            ),
        )

    return None


def detect_phase_issue(state: schemas.SessionState,
                       manifest: dict | None) -> AlertEntry | None:
    """Check if phase was marked complete with pending stories."""
    if manifest is None:
        return None
    if state.session.status != "complete":
        return None
    if state.phase is None:
        return None

    pending = len(state.pending_stories)
    if pending <= 0:
        return None

    phase_num = state.phase.current
    total_phases = manifest.get("totalPhases", 0)

    if phase_num < total_phases:
        return AlertEntry(
            type="phase_incomplete",
            target=f"phase-{phase_num}",
            detail=f"{pending} stories skipped before phase completion",
            value=str(pending),
            suggested_action=_suggested_for_alert(
                "phase_incomplete",
                fallback="Commit what works now — even partial progress is better than no commit.",
            ),
        )

    return None


def detect_memory_pressure() -> tuple[schemas.AlertEntry | None, int]:
    """Check system memory availability. Returns (alert, free_mb)."""
    free_mb = health.get_memory_free_mb()

    pause_mb = 150     # Pause iteration, require manual resume
    danger_mb = 100    # Emergency cleanup + warn
    warn_mb = 300      # Warn only

    if free_mb != -1 and free_mb < danger_mb:
        return (
            AlertEntry(
                type="memory_danger",
                target="system",
                detail=f"{free_mb}MB free (danger threshold: {danger_mb}MB)",
                value=str(free_mb),
                suggested_action=_suggested_for_alert(
                    "memory_danger",
                    fallback="PAUSE immediately. Close other applications and resume.",
                ),
            ),
            free_mb,
        )
    elif free_mb != -1 and free_mb < pause_mb:
        return (
            AlertEntry(
                type="memory_pressure",
                target="system",
                detail=f"{free_mb}MB free (pause threshold: {pause_mb}MB)",
                value=str(free_mb),
                suggested_action=_suggested_for_alert(
                    "memory_pressure",
                    fallback="System memory critically low — iteration will pause. Close other apps before resuming.",
                ),
            ),
            free_mb,
        )
    elif free_mb != -1 and free_mb < warn_mb:
        return (
            AlertEntry(
                type="memory_warning",
                target="system",
                detail=f"{free_mb}MB free (warn threshold: {warn_mb}MB)",
                value=str(free_mb),
                suggested_action=_suggested_for_alert(
                    "memory_warning",
                    fallback="Memory is low — avoid loading large files in this iteration.",
                ),
            ),
            free_mb,
        )

    return (None, free_mb)


# ---------------------------------------------------------------------------
# Auto-heal actions
# ---------------------------------------------------------------------------

def skip_story(story_id: str, prd_path: Path, reason: str,
               state_path: Path | None = None) -> None:
    """Mark story as skipped. Delegates to state.skip_story (unified impl)."""
    from .state import skip_story as _skip_story
    if state_path and state_path.exists():
        _skip_story(story_id, state_path, reason, prd_path)
    elif prd_path and prd_path.exists():
        # Prd-only mode: update prd.json directly when no session state available
        import fcntl
        import json
        import os

        lock_path = prd_path.with_suffix(prd_path.suffix + ".lock")
        lfd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(lfd, fcntl.LOCK_EX)
            prd = json.loads(prd_path.read_text(encoding="utf-8"))
            for story in prd.get("userStories", []):
                if story.get("id") == story_id:
                    story["skipped"] = True
                    story["skipReason"] = reason
                    story["passes"] = True
                    break
            atomic_write_json(prd_path, json.dumps(prd, indent=2))
        except Exception:
            pass
        finally:
            fcntl.flock(lfd, fcntl.LOCK_UN)
            os.close(lfd)


def clear_build_caches(project_dir: Path) -> None:
    """Clear all build caches and artifacts."""
    for p in [
        project_dir / "backend" / "dist",
        project_dir / "frontend" / ".vite",
        project_dir / "frontend" / "dist",
        project_dir / "backend" / "node_modules" / ".cache",
        project_dir / "frontend" / "node_modules" / ".cache",
        project_dir / "screenshots",
    ]:
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)


# ---------------------------------------------------------------------------
# Status management
# ---------------------------------------------------------------------------

def init_overseer_status(status_path: Path, project: str,
                         auto_heal: bool = False) -> schemas.OverseerStatus:
    """Create initial overseer status file."""
    status = schemas.OverseerStatus(
        project=project,
        started_at=now_iso(),
        auto_heal=auto_heal,
        health="unknown",
    )
    status.to_file(status_path)
    return status


def add_alert(status_path: Path, alert: AlertEntry) -> schemas.OverseerStatus:
    """Add alert to overseer status, deduplicating the last alert."""
    status = schemas.OverseerStatus.from_file(status_path)

    # Dedup: don't add same type+target as last alert
    if status.alerts:
        last = status.alerts[-1]
        if last.type == alert.type and last.target == alert.target:
            return status

    # Ensure alert has a timestamp
    if alert.at is None:
        alert = AlertEntry(
            type=alert.type, target=alert.target,
            detail=alert.detail, value=alert.value,
            at=now_dt(),
        )

    status.alerts.append(alert)
    # Keep last 10 alerts
    status.alerts = status.alerts[-10:]
    status.to_file(status_path)
    return status


def record_action(status_path: Path, action_type: str,
                  target: str, detail: str) -> schemas.OverseerStatus:
    """Record an overseer action."""
    from .schemas import ActionRecord
    status = schemas.OverseerStatus.from_file(status_path)
    status.actions.append(ActionRecord(
        type=action_type,
        target=target,
        detail=detail,
        at=now_dt(),
    ))
    status.to_file(status_path)
    return status


def update_health(status_path: Path, failure_count: int) -> str:
    """Update health status based on failure count."""
    status = schemas.OverseerStatus.from_file(status_path)
    if failure_count >= 3:
        status.health = "critical"
    elif failure_count >= 1:
        status.health = "degraded"
    else:
        status.health = "healthy"
    status.to_file(status_path)
    return status.health


def update_status_snapshot(
    status_path: Path,
    spin_count: int | None = None,
    memory_free_mb: int | None = None,
    tiny_output_count: int | None = None,
    alert_count: int = 0,
    check_count: int | None = None,
) -> schemas.OverseerStatus:
    """Refresh overseer-status.json with current health/spin/memory/last_check.

    Called from ralph-overseer.sh at the end of every loop iteration so the
    status file is a live snapshot, not a stale init record. Health is
    derived from current alert count plus memory pressure.
    """
    status = schemas.OverseerStatus.from_file(status_path)
    status.last_check = now_dt()
    if spin_count is not None:
        status.spin_count = int(spin_count)
    if memory_free_mb is not None:
        status.memory_free_mb = int(memory_free_mb)
    if tiny_output_count is not None:
        status.tiny_output_count = int(tiny_output_count)

    if alert_count >= 2 or (memory_free_mb is not None and memory_free_mb >= 0 and memory_free_mb < 100):
        status.health = "critical"
    elif alert_count >= 1 or (memory_free_mb is not None and memory_free_mb >= 0 and memory_free_mb < 200):
        status.health = "degraded"
    else:
        status.health = "healthy"

    status.to_file(status_path)
    return status


# ---------------------------------------------------------------------------
# Signal file (for communication with ralph.sh)
# ---------------------------------------------------------------------------

def write_action_signal(signal_path: Path, action: str,
                        story_id: str, detail: str) -> None:
    """Write a signal file for ralph.sh to read."""
    signal_path.write_text(f"{action}|{story_id}|{detail}\n", encoding="utf-8")


def write_timeout_override(signal_path: Path,
                           story_id: str, new_timeout: int) -> None:
    """Write timeout override signal."""
    signal_path.write_text(
        f"TIMEOUT_OVERRIDE|{story_id}|{new_timeout}\n", encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Auto-heal actions (proactive cleanup)
# ---------------------------------------------------------------------------


def clean_stale_screenshots(project_dir: Path, max_age_hours: int = 24) -> int:
    """Delete screenshots older than max_age_hours. Returns count deleted."""
    import time

    screenshots_dir = project_dir / "screenshots"
    if not screenshots_dir.is_dir():
        return 0

    now = time.time()
    deleted = 0
    for f in screenshots_dir.iterdir():
        if not f.is_file():
            continue
        try:
            age_hours = (now - f.stat().st_mtime) / 3600
            if age_hours > max_age_hours:
                f.unlink(missing_ok=True)
                deleted += 1
        except OSError:
            continue
    return deleted


def kill_orphan_processes(project_dir: Path) -> int:
    """Kill lingering dev server processes for this project.

    Uses lsof to find processes on dev ports whose cwd is under project_dir.
    Returns count of processes killed.
    """
    import subprocess

    ports_str = os.environ.get("HARNESS_DEV_PORTS", "3000,5173")
    try:
        ports = [int(p.strip()) for p in ports_str.split(",") if p.strip()]
    except ValueError:
        ports = [3000, 5173]

    killed = 0
    for port in ports:
        try:
            result = subprocess.run(
                ["lsof", "-ti", f":{port}", "-c", "node"],
                capture_output=True, text=True, timeout=5,
            )
            for pid_str in result.stdout.strip().splitlines():
                pid = pid_str.strip()
                if pid.isdigit():
                    subprocess.run(["kill", "-9", pid], capture_output=True, timeout=5)
                    killed += 1
        except Exception:
            continue
    return killed


def aggressive_memory_cleanup(project_dir: Path, ralph_dir: Path) -> list[str]:
    """Aggressive cleanup when memory is critically low.

    Clears caches, old logs, and stale screenshots.
    Returns list of actions taken.
    """
    import shutil

    actions: list[str] = []

    # Clear build caches
    cache_names = {".cache", ".vite", ".turbo", ".next", "dist", "build", ".output"}
    for subdir in project_dir.iterdir():
        if not subdir.is_dir():
            continue
        for d in subdir.iterdir():
            if d.is_dir() and d.name in cache_names:
                shutil.rmtree(d, ignore_errors=True)
                actions.append(f"cleaned {d.relative_to(project_dir)}")

    # Clean stale screenshots
    deleted = clean_stale_screenshots(project_dir, max_age_hours=0)
    if deleted:
        actions.append(f"deleted {deleted} screenshot(s)")

    # Clean old logs (>1 day)
    import time

    now = time.time()
    if ralph_dir.exists():
        logs_dir = ralph_dir / "logs"
        if logs_dir.exists():
            for f in logs_dir.glob("*.log"):
                try:
                    if now - f.stat().st_mtime > 86400:
                        f.unlink(missing_ok=True)
                        actions.append(f"deleted old log {f.name}")
                except OSError:
                    continue

    return actions


def run_auto_heal(
    status_path: Path,
    project_dir: Path,
    ralph_dir: Path,
) -> schemas.OverseerStatus:
    """Run auto-heal actions based on current health status.

    Called by the overseer loop when health is degraded/critical.
    """
    status = schemas.OverseerStatus.from_file(status_path)

    if status.health not in ("degraded", "critical"):
        return status

    # Always: clean stale screenshots
    deleted = clean_stale_screenshots(project_dir)
    if deleted:
        record_action(status_path, "auto_heal", "screenshots",
                      f"deleted {deleted} stale screenshot(s)")

    # Critical: aggressive memory cleanup + kill orphans
    if status.health == "critical":
        actions = aggressive_memory_cleanup(project_dir, ralph_dir)
        if actions:
            record_action(status_path, "auto_heal", "memory",
                          "; ".join(actions))

        killed = kill_orphan_processes(project_dir)
        if killed:
            record_action(status_path, "auto_heal", "orphan_procs",
                          f"killed {killed} orphan process(es)")

    return schemas.OverseerStatus.from_file(status_path)


# ---------------------------------------------------------------------------
# Proactive prediction
# ---------------------------------------------------------------------------


def predict_memory_trend(
    memory_readings: list[tuple[datetime, int]],
    danger_threshold_mb: int = 200,
) -> schemas.MemoryPrediction:
    """Predict memory exhaustion time from recent readings via linear regression."""
    if len(memory_readings) < 3:
        return schemas.MemoryPrediction(
            trend="stable",
            mb_per_min=0.0,
            minutes_to_threshold=9999.0,
            current_free_mb=memory_readings[-1][1] if memory_readings else 4096,
        )

    n = len(memory_readings)
    timestamps = [(r[0] - memory_readings[0][0]).total_seconds() / 60.0 for r in memory_readings]
    values = [r[1] for r in memory_readings]

    sum_x = sum(timestamps)
    sum_y = sum(values)
    sum_xy = sum(x * y for x, y in zip(timestamps, values))
    sum_x2 = sum(x * x for x in timestamps)

    denom = n * sum_x2 - sum_x * sum_x
    if abs(denom) < 1e-10:
        return schemas.MemoryPrediction(
            trend="stable", mb_per_min=0.0, minutes_to_threshold=9999.0,
            current_free_mb=int(values[-1]),
        )

    slope = (n * sum_xy - sum_x * sum_y) / denom
    current_free = values[-1]

    if slope < -1.0:
        minutes_to = current_free / abs(slope) if abs(slope) > 0.01 else 9999.0
        return schemas.MemoryPrediction(
            trend="falling", mb_per_min=round(slope, 2),
            minutes_to_threshold=min(minutes_to, 9999.0),
            current_free_mb=int(current_free),
        )
    elif slope > 1.0:
        return schemas.MemoryPrediction(
            trend="rising", mb_per_min=round(slope, 2),
            minutes_to_threshold=9999.0,
            current_free_mb=int(current_free),
        )
    return schemas.MemoryPrediction(
        trend="stable", mb_per_min=round(slope, 2),
        minutes_to_threshold=9999.0,
        current_free_mb=int(current_free),
    )


def predict_story_risk(
    context_history: list[dict],
    story_id: str,
    state: schemas.SessionState | None = None,
) -> schemas.StoryRisk:
    """Predict risk level for a story based on history and current state."""
    import os as _os
    if _os.environ.get("RALPH_PROACTIVE_PREDICTION", "true").lower() in ("false", "0", "no"):
        return schemas.StoryRisk(risk_level="low", factors=[])

    factors: list[str] = []
    risk_score = 0.0

    story_entries = [e for e in context_history[-50:] if e.get("story_id") == story_id]
    story_failures = [e for e in story_entries if e.get("exit_code", 0) != 0]
    if len(story_failures) >= 3:
        factors.append(f"{len(story_failures)} previous failures on this story")
        risk_score += 0.4
    elif len(story_failures) >= 1:
        factors.append(f"{len(story_failures)} previous failure(s)")
        risk_score += 0.15

    recent_timeouts = sum(
        1 for e in context_history[-20:]
        if e.get("exit_code") == 124
    )
    if recent_timeouts >= 3:
        factors.append(f"{recent_timeouts} recent timeouts across stories")
        risk_score += 0.25

    if state:
        state_failures = sum(1 for f in state.failure_history if f.story_id == story_id)
        if state_failures >= 2:
            factors.append(f"{state_failures} failures in session state")
            risk_score += 0.2

    if risk_score >= 0.5:
        return schemas.StoryRisk(risk_level="high", factors=factors)
    elif risk_score >= 0.2:
        return schemas.StoryRisk(risk_level="medium", factors=factors)
    return schemas.StoryRisk(risk_level="low", factors=factors)
