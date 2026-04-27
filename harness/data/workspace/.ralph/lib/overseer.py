"""Overseer detectors — port of ralph-overseer.sh monitoring daemon logic."""

from __future__ import annotations

import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

CST8 = timezone(timedelta(hours=8))

from . import schemas
from .schemas import AlertEntry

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


def _now_dt() -> str:
    from datetime import datetime, timedelta, timezone
    CST8 = timezone(timedelta(hours=8))
    return datetime.now(CST8).strftime("%Y-%m-%dT%H:%M:%S+08:00")


# ---------------------------------------------------------------------------
# Detector functions — each returns AlertEntry | None
# ---------------------------------------------------------------------------

def detect_stuck_story(state: schemas.SessionState, prd: dict | None,
                       max_story_attempts: int = 4,
                       max_timeout_per_story: int = 2) -> AlertEntry | None:
    """Check if current story has exceeded max attempts or timeouts."""
    story_id = state.current_story.id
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
                    prev_pending_count: int,
                    spin_count: int,
                    max_spin_iterations: int = 3) -> tuple[AlertEntry | None, int]:
    """Detect if agent is spinning (no story completions across iterations).

    Returns (alert_or_none, updated_spin_count).
    """
    last_exit = state.session.last_exit_code
    pending_count = len(state.pending_stories)

    if last_exit == 0 and pending_count == prev_pending_count and prev_pending_count != 999:
        spin_count += 1
        if spin_count >= max_spin_iterations:
            return (
                AlertEntry(
                    type="spinning",
                    target=state.current_story.id,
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
    story_id = state.current_story.id
    if not story_id:
        return None

    timeout_count = sum(
        1 for e in state.failure_history
        if e.story_id == story_id and e.failure_type == "timeout"
    )

    if timeout_count == 1:
        current_timeout = state.current_story.timeout_seconds or 900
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
    import platform

    free_mb = -1  # unknown

    if platform.system() == "Darwin":
        try:
            result = subprocess.run(
                ["vm_stat"], capture_output=True, text=True,
            )
            page_size = 4096  # default
            for line in result.stdout.splitlines():
                if "page size" in line:
                    page_size = int(line.split()[-2])
                    break

            pages = {}
            for line in result.stdout.splitlines():
                if ":" in line and not line.startswith('"'):
                    key = line.split(":")[0].strip()
                    try:
                        pages[key] = int(line.split(":")[1].strip().rstrip("."))
                    except ValueError:
                        pass
            # macOS caches aggressively into inactive+speculative pages;
            # these are reclaimable by the OS on demand. Without them,
            # free_mb is drastically under-reported (e.g. 95MB vs 3500MB
            # on a 16GB system with 43% actually available).
            free_pages = pages.get("Pages free", 0)
            purgeable = pages.get("Pages purgeable", 0)
            speculative = pages.get("Pages speculative", 0)
            inactive = pages.get("Pages inactive", 0)
            free_mb = (free_pages + purgeable + speculative + inactive) * page_size // (1024 * 1024)
        except (subprocess.SubprocessError, ValueError, IndexError):
            pass

    elif platform.system() == "Linux":
        try:
            with open("/proc/meminfo") as f:
                for line in f:
                    if line.startswith("MemAvailable:"):
                        free_mb = int(line.split()[1]) // 1024
                        break
        except (FileNotFoundError, ValueError, KeyError):
            pass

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
    """Mark story as skipped in prd.json and sync session-state.json.

    Updates both files atomically to maintain consistency between the
    declarative (prd.json) and actual (session-state.json) state views.
    """
    import fcntl
    import json
    import os

    if not prd_path.exists():
        return

    lock_path = prd_path.with_suffix(prd_path.suffix + ".lock")
    lfd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(lfd, fcntl.LOCK_EX)

        # --- Update prd.json ---
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        for story in prd.get("userStories", []):
            if story.get("id") == story_id:
                story["skipped"] = True
                story["skipReason"] = reason
                story["passes"] = True
                break
        tmp = prd_path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(prd, indent=2), encoding="utf-8")
            tmp.rename(prd_path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

        # --- Sync session-state.json (if available) ---
        if state_path and state_path.exists():
            try:
                from . import state as st

                state = st.load_state(state_path)
                if story_id in state.pending_stories:
                    state.pending_stories = [
                        s for s in state.pending_stories if s != story_id
                    ]
                if story_id not in state.skipped_stories:
                    state.skipped_stories.append(story_id)
                # Only downgrade status if still running (not already terminal)
                if state.session.status == "running":
                    state.session.status = "needs_review"
                st.save_state(state_path, state)
            except Exception:
                # Best-effort: skip_state sync failure should not block prd update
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
        started_at=_now_dt(),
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
            at=datetime.now(CST8),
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
        at=datetime.now(CST8),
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
