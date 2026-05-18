"""Core state operations — pure functions accepting/returning typed models.

All I/O goes through Path objects; atomic writes use .tmp + rename with
automatic cleanup on failure.
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Generator

from . import schemas
from .schemas import atomic_write_json
from .tz import CST8, now_iso, now_dt


# ---------------------------------------------------------------------------
# File locking (POSIX advisory locks, compatible with bash flock)
# ---------------------------------------------------------------------------


def _lock_path(state_path: Path) -> Path:
    """Derive lock file path from state file path."""
    return state_path.with_suffix(state_path.suffix + ".lock")


@contextmanager
def _state_lock(state_path: Path, exclusive: bool = True) -> Generator[None, None, None]:
    """Acquire a POSIX advisory lock around state I/O.

    Uses fcntl.flock which is wire-compatible with the ``flock`` CLI utility
    used in bash scripts.  This ensures Python and bash writers can coordinate
    access to the same state file.
    """
    lock_file = _lock_path(state_path)
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------


def load_state(path: Path) -> schemas.SessionState:
    """Load and validate session-state.json. Raises ValidationError on corruption."""
    with _state_lock(path, exclusive=False):
        return schemas.SessionState.from_file(path)


def save_state(path: Path, state: schemas.SessionState) -> None:
    """Atomic write with .tmp cleanup on failure."""
    with _state_lock(path, exclusive=True):
        state.to_file(path)


def init_state(
    path: Path,
    project_name: str,
    project_dir: str,
    session_name: str,
    tool: str,
    max_iterations: int,
    prd_path: Path | None = None,
    *,
    phase_num: int | None = None,
    total_phases: int | None = None,
    phase_title: str = "",
) -> schemas.SessionState:
    """Create a brand-new session-state.json for a fresh Ralph run.

    Reads pending/completed story IDs from prd.json if available.
    Accepts optional phase info for multi-phase mode init.
    """
    now = now_iso()
    _dt = now_dt()
    pending_ids: list[str] = []
    completed_ids: list[str] = []

    if prd_path and prd_path.exists():
        import json as _json

        try:
            prd = _json.loads(prd_path.read_text(encoding="utf-8"))
            for story in prd.get("userStories", []):
                if story.get("passes") is False:
                    pending_ids.append(story["id"])
                elif story.get("passes") is True:
                    completed_ids.append(story["id"])
        except (json.JSONDecodeError, KeyError):
            pass

    session_id = f"{session_name}-{_dt.strftime('%Y%m%d-%H%M%S')}"

    state = schemas.SessionState(
        project=project_name,
        project_dir=project_dir,
        session=schemas.SessionInfo(
            id=session_id,
            started_at=_dt,
            tool=tool,
            tmux_session=session_name,
            max_iterations=max_iterations,
            current_iteration=0,
            last_iteration_end=_dt,
            last_exit_code=0,
            status="running",
        ),
        current_story=schemas.CurrentStory(
            id="",
            title="",
            attempt_number=0,
            started_at=_dt,
            timeout_seconds=0,
        ),
        pending_stories=pending_ids,
        completed_stories=[
            schemas.CompletedStory(id=sid) for sid in completed_ids
        ],
        failure_history=[],
        heart_beat=schemas.HeartbeatInfo(
            last_write=_dt,
            stale_threshold_seconds=600,
        ),
        skipped_stories=[],
    )

    # Set phase context immediately for multi-phase mode
    if phase_num is not None and total_phases is not None:
        state.phase = schemas.PhaseInfo(
            current=phase_num,
            total=total_phases,
            title=phase_title,
        )

    with _state_lock(path, exclusive=True):
        state.to_file(path)
    return state


def update_iteration(
    path: Path,
    iteration: int,
    exit_code: int,
    duration: int,
    story_id: str,
    story_title: str,
    pending_ids: list[str],
    session_name: str,
    timeout: int,
) -> schemas.SessionState:
    """Write per-iteration state updates."""
    state = load_state(path)
    now = now_iso()
    _dt = now_dt()

    # Compute attempt number
    old_story = state.current_story.id if state.current_story else ""
    old_attempt = state.current_story.attempt_number if state.current_story else 0
    if exit_code != 0 and old_story == story_id:
        new_attempt = old_attempt + 1
    elif old_story != story_id:
        new_attempt = 1
    else:
        new_attempt = old_attempt

    # Compute startedAt: keep existing if same story
    started_at = state.current_story.started_at if state.current_story and old_story == story_id else _dt

    state.session.current_iteration = iteration
    state.session.last_iteration_end = _dt
    state.session.last_exit_code = exit_code

    # Determine session status based on exit code
    from . import workflow_guard as _wg

    if exit_code == 0:
        new_status = "running"
    elif exit_code == 124:
        new_status = "recovering"
    else:
        new_status = "recovering"

    ok, reason = _wg.validate_state_transition(state.session.status, new_status)
    if not ok:
        import logging
        logging.getLogger("ralph").warning(
            "update_iteration: blocked invalid transition %s → %s: %s",
            state.session.status, new_status, reason,
        )
    else:
        state.session.status = new_status

    state.session.tmux_session = session_name

    state.current_story = schemas.CurrentStory(
        id=story_id,
        title=story_title,
        attempt_number=new_attempt,
        started_at=started_at,
        timeout_seconds=timeout,
    )

    state.pending_stories = pending_ids
    state.heart_beat.last_write = _dt

    save_state(path, state)
    return state


def record_failure(
    failure_path: Path,
    state_path: Path,
    story_id: str,
    story_title: str,
    iteration: int,
    exit_code: int,
    timeout: int,
    duration: int,
    last_output_lines: list[str] | None = None,
    last_progress_entry: str = "N/A",
    progress_path: Path | None = None,
    failure_type: str | None = None,
) -> tuple[schemas.FailureSnapshot, schemas.SessionState]:
    """Write failure-snapshot.json and append to failureHistory in session-state."""
    now = now_iso()
    _dt = now_dt()

    # Classify failure type (with override support for idle_loop, budget_exhausted, etc.)
    if failure_type:
        ft = failure_type
    elif exit_code == 124:
        ft = "timeout"
    elif exit_code == 137:
        ft = "oom_kill"
    elif exit_code == 134:
        ft = "abort"
    elif exit_code != 0:
        ft = "crash"
    else:
        ft = "unknown"

    diagnosis_map = {
        "timeout": f"Story {story_id} timed out after {timeout}s",
        "oom_kill": "Process killed by OOM (exit 137)",
        "abort": "Process aborted (exit 134)",
        "crash": f"Process crashed with exit code {exit_code}",
        "idle_loop": f"Agent idle loop detected — {duration}s iterations",
        "budget_exhausted": f"Story exceeded iteration budget",
    }
    diagnosis = diagnosis_map.get(ft, f"Failure: {ft}")

    # Count previous failures for this story
    prev_count = 0
    if state_path.exists():
        state = load_state(state_path)
        prev_count = sum(
            1 for e in state.failure_history if e.story_id == story_id
        )
    attempt_num = prev_count + 1

    snapshot = schemas.FailureSnapshot(
        story_id=story_id,
        story_title=story_title,
        iteration=iteration,
        attempt_number=attempt_num,
        exit_code=exit_code,
        failure_type=ft,
        timeout_seconds=timeout,
        duration_seconds=duration,
        timestamp=_dt,
        last_output_lines=last_output_lines or [],
        last_progress_entry=last_progress_entry,
        recovery_attempts=0,
        max_recovery_attempts=3,
        skipped=False,
        diagnosis=schemas.DiagnosisEntry(category=ft, details=diagnosis),
    )
    snapshot.to_file(failure_path)

    # Append to failureHistory
    if state_path.exists():
        state = load_state(state_path)
        state.failure_history.append(
            schemas.FailureEntry(
                story_id=story_id,
                attempt_number=attempt_num,
                exit_code=exit_code,
                failure_type=ft,
                timestamp=_dt,
                diagnosis=diagnosis,
                recovery_action="pending",
            )
        )
        save_state(state_path, state)
    else:
        # Create minimal state
        state = schemas.SessionState(
            project="unknown",
            project_dir="",
            session=schemas.SessionInfo(
                id="",
                started_at=_dt,
                tool="",
                tmux_session="",
                max_iterations=0,
                current_iteration=iteration,
                last_iteration_end=_dt,
                last_exit_code=exit_code,
                status="running",
            ),
            current_story=schemas.CurrentStory(
                id=story_id,
                title=story_title,
                attempt_number=attempt_num,
                started_at=_dt,
                timeout_seconds=timeout,
            ),
            pending_stories=[],
            completed_stories=[],
            failure_history=[
                schemas.FailureEntry(
                    story_id=story_id,
                    attempt_number=attempt_num,
                    exit_code=exit_code,
                    failure_type=ft,
                    timestamp=_dt,
                    diagnosis=diagnosis,
                    recovery_action="pending",
                )
            ],
            heart_beat=schemas.HeartbeatInfo(last_write=_dt),
        )
        save_state(state_path, state)

    return snapshot, state


def record_story_complete(
    path: Path,
    story_id: str,
    exit_code: int = 0,
    duration: int = 0,
) -> schemas.SessionState:
    """Move a story from pending to completed (idempotent — skip if already recorded).

    Only records stories that completed with exit code 0. Timeouts (124),
    crashes, and other failures are NOT recorded as completed — they go
    through the recovery pipeline instead.
    """
    if exit_code != 0:
        return load_state(path)

    state = load_state(path)

    # Idempotent: skip if this story is already recorded as completed
    if any(s.id == story_id for s in state.completed_stories):
        return state

    _dt = now_dt()

    state.completed_stories.append(
        schemas.CompletedStory(
            id=story_id,
            completed_at=_dt,
            exit_code=exit_code,
            duration_seconds=duration,
        )
    )
    state.pending_stories = [s for s in state.pending_stories if s != story_id]

    save_state(path, state)
    return state


def mark_session_status(path: Path, status: str) -> schemas.SessionState:
    """Set the overall session status string with transition validation."""
    from . import workflow_guard as wg

    state = load_state(path)
    old_status = state.session.status
    ok, reason = wg.validate_state_transition(old_status, status)
    if not ok:
        raise ValueError(reason)
    state.session.status = status  # type: ignore[assignment]
    save_state(path, state)
    return state


def increment_story_attempt(path: Path, story_id: str) -> int:
    """Increment the per-story attempt counter. Returns new count."""
    state = load_state(path)
    current = state.story_attempts.get(story_id, 0)
    current += 1
    state.story_attempts[story_id] = current
    save_state(path, state)
    return current


def get_story_attempt_count(path: Path, story_id: str) -> int:
    """Read the per-story attempt counter without modifying it."""
    state = load_state(path)
    return state.story_attempts.get(story_id, 0)


def set_phase(
    path: Path, phase_num: int, total_phases: int, phase_title: str
) -> schemas.SessionState:
    """Update phase context in session-state for multi-phase mode."""
    state = load_state(path)
    state.phase = schemas.PhaseInfo(
        current=phase_num,
        total=total_phases,
        title=phase_title,
    )
    save_state(path, state)
    return state


def reset_for_phase(
    path: Path,
    prd_path: Path,
) -> schemas.SessionState:
    """Reset currentStory and pendingStories from a new phase's prd.json.

    Called by ralph-phases.sh when advancing to the next phase.
    Ensures session-state matches the new phase's prd.json so the
    agent starts on the correct story instead of carrying over the
    previous phase's currentStory.
    """
    state = load_state(path)
    _dt = now_dt()

    import json as _json

    pending_ids: list[str] = []
    first_story_id = ""
    first_story_title = ""

    if prd_path.exists():
        try:
            prd = _json.loads(prd_path.read_text(encoding="utf-8"))
            for story in prd.get("userStories", []):
                if story.get("passes") is False:
                    pending_ids.append(story["id"])
            if pending_ids:
                first_story_id = pending_ids[0]
                first_story_title = next(
                    (
                        s.get("title", "")
                        for s in prd.get("userStories", [])
                        if s.get("id") == first_story_id
                    ),
                    "",
                )
        except (_json.JSONDecodeError, KeyError):
            pass

    # Read per-story timeout from prd.json (default 900s)
    story_timeout = 900
    if prd_path.exists():
        try:
            prd = _json.loads(prd_path.read_text(encoding="utf-8"))
            for s in prd.get("userStories", []):
                if s.get("id") == first_story_id and s.get("timeout"):
                    story_timeout = int(s["timeout"])
                    break
            # US-FINAL always gets extended timeout
            if first_story_id and first_story_id.startswith("US-FINAL"):
                story_timeout = 1200
        except (ValueError, _json.JSONDecodeError, KeyError):
            pass

    state.current_story = schemas.CurrentStory(
        id=first_story_id,
        title=first_story_title,
        attempt_number=1,
        started_at=_dt,
        timeout_seconds=story_timeout,
    )
    state.pending_stories = pending_ids

    from . import workflow_guard as _wg2
    ok, reason = _wg2.validate_state_transition(state.session.status, "running")
    if not ok:
        import logging
        logging.getLogger("ralph").warning(
            "wake_up_session: blocked invalid transition %s → running: %s",
            state.session.status, reason,
        )
        state.session.status = "ready"
    else:
        state.session.status = "running"
    state.session.last_iteration_end = _dt

    save_state(path, state)
    return state


# ---------------------------------------------------------------------------
# Recovery context
# ---------------------------------------------------------------------------


def build_recovery_context(
    state_path: Path, prd_path: Path | None = None
) -> dict:
    """Build a JSON recovery context object for injection into Ralph's prompt."""
    state = load_state(state_path)

    completed_ids = [s.id for s in state.completed_stories]
    current_id = state.current_story.id if state.current_story else ""
    current_attempt = state.current_story.attempt_number if state.current_story else 0

    failure_type = "none"
    if state.failure_history:
        failure_type = state.failure_history[-1].failure_type

    remaining = state.session.max_iterations - state.session.current_iteration

    pending_ids = state.pending_stories
    if prd_path and prd_path.exists():
        import json as _json
        try:
            prd = _json.loads(prd_path.read_text(encoding="utf-8"))
            pending_ids = [
                s["id"] for s in prd.get("userStories", []) if s.get("passes") is False
            ]
        except (json.JSONDecodeError, KeyError):
            pass

    return {
        "mode": "recovery",
        "completedStories": completed_ids,
        "currentStory": current_id,
        "attemptNumber": current_attempt,
        "lastFailure": failure_type,
        "remainingIterations": remaining,
        "pendingStories": pending_ids,
    }


# ---------------------------------------------------------------------------
# Working tree snapshots (git stash)
# ---------------------------------------------------------------------------


def ensure_ralph_gitignore(project_dir: Path) -> None:
    """No-op — projects no longer have .ralph/ directories."""
    return


_MAX_STASH_UNTRACKED_FILES = 200
"""Max untracked files allowed before stash falls back to auto-commit."""

_COMMON_BLOAT_DIRS = {
    "node_modules", ".next", "dist", ".cache", ".venv", ".turbo",
    ".expo", "build", ".output", "target", "vendor", ".tox",
}


def _check_working_tree_size(project_dir: Path) -> int:
    """Count untracked files (excluding gitignored). Returns 0 on error."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=project_dir, capture_output=True, text=True,
        )
        return len([f for f in result.stdout.strip().split("\n") if f])
    except (subprocess.SubprocessError, FileNotFoundError):
        return 0


def _ensure_bloat_gitignore(project_dir: Path) -> None:
    """Add common large directories to .gitignore if they exist but aren't tracked."""
    gitignore_path = project_dir / ".gitignore"
    existing = gitignore_path.read_text(encoding="utf-8") if gitignore_path.exists() else ""

    new_entries: list[str] = []
    for d in _COMMON_BLOAT_DIRS:
        candidate = project_dir / d
        if candidate.is_dir() and d not in existing:
            new_entries.append(d)

    if new_entries:
        with gitignore_path.open("a", encoding="utf-8") as f:
            f.write("\n# Added by Ralph snapshot guard\n")
            for entry in new_entries:
                f.write(f"{entry}/\n")


def _fallback_commit_snapshot(project_dir: Path, story_id: str) -> bool:
    """Auto-commit working tree changes as fallback when stash is too large.

    Returns True if commit was made, False otherwise.
    """
    try:
        # Stage all changes
        add_result = subprocess.run(
            ["git", "add", "-A"],
            cwd=project_dir, capture_output=True,
        )
        if add_result.returncode != 0:
            return False

        # Only commit if there's something to commit
        diff_result = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=project_dir, capture_output=True,
        )
        if diff_result.returncode == 0:
            return False

        msg = f"chore: snapshot {story_id} — working tree too large for stash, {now_iso()[:10]}"
        subprocess.run(
            ["git", "commit", "-m", msg],
            cwd=project_dir, capture_output=True,
        )
        return True
    except (subprocess.SubprocessError, FileNotFoundError):
        return False


def _record_commit_snapshot(
    state_path: Path, project_dir: Path, story_id: str
) -> schemas.SnapshotEntry | None:
    """Record a fallback commit as a SnapshotEntry (no stash_id available)."""
    # Get the HEAD commit hash as pseudo-stash-id
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=project_dir, capture_output=True, text=True,
        )
        commit_hash = result.stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        commit_hash = ""

    if not commit_hash:
        return None

    # Get changed files from the last commit
    files_result = subprocess.run(
        ["git", "diff", "--name-only", "HEAD~1..HEAD"],
        cwd=project_dir, capture_output=True, text=True,
    )
    changed_files = [
        f for f in files_result.stdout.strip().split("\n") if f
    ][:50]

    _dt = now_dt()
    entry = schemas.SnapshotEntry(
        stash_id=f"commit:{commit_hash[:12]}",
        story_id=story_id,
        message=f"fallback-snapshot-{story_id}",
        captured_at=_dt,
        files=changed_files,
    )

    state = load_state(state_path)
    if state.recovery is None:
        state.recovery = schemas.RecoveryContext()
    state.recovery.snapshots.append(entry)
    save_state(state_path, state)

    return entry


def snapshot_working_tree(
    state_path: Path, project_dir: Path, story_id: str
) -> schemas.SnapshotEntry | None:
    """Capture uncommitted changes via git stash and record in session-state.

    Falls back to auto-commit when the working tree is too large for a stash
    (e.g. thousands of untracked files from node_modules, build artifacts).
    """
    if not project_dir.exists():
        return None
    # Skip snapshot when no story is active (phase transitions, idle iterations)
    if not story_id:
        return None

    ensure_ralph_gitignore(project_dir)
    _ensure_bloat_gitignore(project_dir)

    # Check if working tree is dirty
    try:
        diff_out = subprocess.run(
            ["git", "diff", "--quiet"],
            cwd=project_dir, capture_output=True,
        )
        staged_out = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=project_dir, capture_output=True,
        )
        untracked = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=project_dir, capture_output=True, text=True,
        )

        is_dirty = (
            diff_out.returncode != 0
            or staged_out.returncode != 0
            or untracked.stdout.strip()
        )
        if not is_dirty:
            return None
    except FileNotFoundError:
        return None

    import time

    # --- Size check: avoid bloated stash on large untracked trees ---
    untracked_count = _check_working_tree_size(project_dir)
    if untracked_count > _MAX_STASH_UNTRACKED_FILES:
        # Fall back: auto-commit changes instead of stashing
        _fallback_commit_snapshot(project_dir, story_id)
        return _record_commit_snapshot(state_path, project_dir, story_id)

    stash_msg = f"ralph-snapshot-{story_id}-{int(time.time())}"

    try:
        subprocess.run(
            ["git", "stash", "push", "-u", "-m", stash_msg],
            cwd=project_dir, capture_output=True, check=True,
        )
    except subprocess.CalledProcessError:
            return None

    # Get stash ID
    stash_result = subprocess.run(
        ["git", "stash", "list", "-1", "--format=%H"],
        cwd=project_dir, capture_output=True, text=True,
    )
    stash_id = stash_result.stdout.strip()

    # Get changed files
    files_result = subprocess.run(
        ["git", "stash", "show", "--name-only", "stash@{0}"],
        cwd=project_dir, capture_output=True, text=True,
    )
    changed_files = [
        f for f in files_result.stdout.strip().split("\n") if f
    ][:50]

    _dt = now_dt()
    entry = schemas.SnapshotEntry(
        stash_id=stash_id,
        story_id=story_id,
        message=stash_msg,
        captured_at=_dt,
        files=changed_files,
    )

    # Record in session-state under recovery.snapshots
    state = load_state(state_path)
    if state.recovery is None:
        state.recovery = schemas.RecoveryContext()
    state.recovery.snapshots.append(entry)
    save_state(state_path, state)

    return entry


def restore_working_tree(
    state_path: Path, project_dir: Path
) -> bool:
    """Restore working tree from most recent snapshot (pop the stash)."""
    if not state_path.exists() or not project_dir.exists():
        return False

    state = load_state(state_path)
    if not state.recovery or not state.recovery.snapshots:
        return False

    snapshot = state.recovery.snapshots[-1]
    stash_id = snapshot.stash_id
    story_id = snapshot.story_id

    # Verify stash still exists
    list_result = subprocess.run(
        ["git", "stash", "list", "--format=%H"],
        cwd=project_dir, capture_output=True, text=True,
    )
    if stash_id not in list_result.stdout:
        return False

    # Pop the stash
    pop_result = subprocess.run(
        ["git", "stash", "pop", stash_id],
        cwd=project_dir, capture_output=True, text=True,
    )
    if pop_result.returncode != 0:
        return False

    # Remove the restored snapshot
    state.recovery.snapshots = state.recovery.snapshots[:-1]
    save_state(state_path, state)

    return True


# ---------------------------------------------------------------------------
# Skip story (unified — replaces recovery.skip_story and overseer.skip_story)
# ---------------------------------------------------------------------------


def skip_story(
    story_id: str,
    state_path: Path,
    reason: str = "max_recovery_attempts_exceeded",
    prd_path: Path | None = None,
) -> SessionState:
    """Mark story as skipped and set session status to needs_review.

    Updates both session-state.json and (optionally) prd.json atomically
    under a single fcntl lock on the state file. prd.json is the
    declarative source of truth (must update); session-state is
    best-effort (only downgrades status if currently "running").
    """
    # --- Sync prd.json first (declarative SSOT) ---
    if prd_path and prd_path.exists():
        try:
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
                        story["skipStatus"] = "deferred"
                        break
                atomic_write_json(prd_path, json.dumps(prd, indent=2))
            finally:
                fcntl.flock(lfd, fcntl.LOCK_UN)
                os.close(lfd)
        except Exception:
            pass  # Best-effort: prd sync failure should not block session update

    # --- Sync session-state.json ---
    state = load_state(state_path)
    if story_id in state.pending_stories:
        state.pending_stories = [s for s in state.pending_stories if s != story_id]
    if story_id not in state.skipped_stories:
        state.skipped_stories.append(story_id)
    # Only downgrade status if still running (not already terminal)
    if state.session.status == "running":
        from . import workflow_guard as _wg3
        ok, reason = _wg3.validate_state_transition(state.session.status, "needs_review")
        if not ok:
            import logging
            logging.getLogger("ralph").warning(
                "skip_story: blocked invalid transition %s → needs_review: %s",
                state.session.status, reason,
            )
        else:
            state.session.status = "needs_review"
    save_state(state_path, state)
    return state


# ---------------------------------------------------------------------------
# Recovery config helpers
# ---------------------------------------------------------------------------


def get_timeout_override(recovery_path: Path, story_id: str) -> int:
    """Get timeout override for a story (returns 0 if no override)."""
    if not recovery_path.exists():
        return 0
    config = schemas.RecoveryConfig.from_file(recovery_path)
    return config.story_timeout_overrides.get(story_id, 0)


def set_timeout_override(
    recovery_path: Path, story_id: str, new_timeout: int
) -> schemas.RecoveryConfig:
    """Set timeout override for a story."""
    if recovery_path.exists():
        config = schemas.RecoveryConfig.from_file(recovery_path)
    else:
        config = schemas.RecoveryConfig()

    config.story_timeout_overrides[story_id] = new_timeout
    config.total_recovery_count += 1
    config.to_file(recovery_path)
    return config


# ---------------------------------------------------------------------------
# PRD file operations (plain JSON, not Pydantic-backed)
# ---------------------------------------------------------------------------


def prd_set_story_pass(prd_path: Path, story_id: str, passes: bool) -> dict:
    """Set the passes field on a story in prd.json.

    Returns the updated story dict, or {} if story not found.
    """
    lock_path = prd_path.with_suffix(prd_path.suffix + ".lock")
    lfd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(lfd, fcntl.LOCK_EX)
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        updated = {}
        for story in prd.get("userStories", []):
            if story.get("id") == story_id:
                story["passes"] = passes
                updated = story
                break
        atomic_write_json(prd_path, json.dumps(prd, indent=2, ensure_ascii=False))
        return updated
    finally:
        fcntl.flock(lfd, fcntl.LOCK_UN)
        os.close(lfd)


def prd_add_stories(prd_path: Path, stories: list[dict]) -> int:
    """Append stories to prd.json userStories array.

    Returns the new total count of user stories.
    """
    lock_path = prd_path.with_suffix(prd_path.suffix + ".lock")
    lfd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(lfd, fcntl.LOCK_EX)
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
        prd.setdefault("userStories", []).extend(stories)
        atomic_write_json(prd_path, json.dumps(prd, indent=2, ensure_ascii=False))
        return len(prd["userStories"])
    finally:
        fcntl.flock(lfd, fcntl.LOCK_UN)
        os.close(lfd)


def manifest_update_phase(
    manifest_path: Path, current_phase: int, last_completed_phase: int
) -> dict:
    """Update currentPhase and lastCompletedPhase in manifest.json.

    Returns the updated manifest dict.
    """
    lock_path = manifest_path.with_suffix(manifest_path.suffix + ".lock")
    lfd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(lfd, fcntl.LOCK_EX)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["currentPhase"] = current_phase
        manifest["lastCompletedPhase"] = last_completed_phase
        atomic_write_json(
            manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False)
        )
        return manifest
    finally:
        fcntl.flock(lfd, fcntl.LOCK_UN)
        os.close(lfd)
