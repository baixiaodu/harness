"""Lifecycle control module — pause, resume, stop, retry, rollback, reset.

Writes .lifecycle signal files consumed by the Ralph main loop at iteration
boundaries.  Signal format: COMMAND|arg1|arg2 (single line, atomically read-and-cleared).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_MAX_STORY_RETRIES = 3
LIFECYCLE_FILENAME = ".lifecycle"


# ---------------------------------------------------------------------------
# Signal file I/O
# ---------------------------------------------------------------------------


def _lifecycle_path(runtime_dir: Path) -> Path:
    state_dir = runtime_dir / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / LIFECYCLE_FILENAME


def write_lifecycle_signal(
    runtime_dir: Path, command: str, *args: str
) -> Path:
    """Atomically write a .lifecycle signal file. Uses the same lock pattern as _ralph_write_signal."""
    content = "|".join((command,) + args)
    signal_file = _lifecycle_path(runtime_dir)
    lock_file = signal_file.with_suffix(signal_file.suffix + ".lock")

    if _has_flock():
        import fcntl

        with open(lock_file, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            signal_file.write_text(content, encoding="utf-8")
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    else:
        lock_dir = signal_file.with_suffix(signal_file.suffix + ".lock.d")
        for _ in range(50):  # max 5s
            try:
                lock_dir.mkdir()
                break
            except FileExistsError:
                import time

                time.sleep(0.1)
        else:
            raise OSError(f"Could not acquire lock for {signal_file}")
        try:
            signal_file.write_text(content, encoding="utf-8")
        finally:
            lock_dir.rmdir()

    return signal_file


def read_and_clear_signal(runtime_dir: Path) -> str | None:
    """Read and atomically remove the .lifecycle signal. Returns None if no signal."""
    signal_file = _lifecycle_path(runtime_dir)
    if not signal_file.exists():
        return None

    lock_file = signal_file.with_suffix(signal_file.suffix + ".lock")
    content: str | None = None

    if _has_flock():
        import fcntl

        with open(lock_file, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            if signal_file.exists():
                content = signal_file.read_text(encoding="utf-8").strip()
                signal_file.unlink()
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    else:
        lock_dir = signal_file.with_suffix(signal_file.suffix + ".lock.d")
        for _ in range(50):
            try:
                lock_dir.mkdir()
                break
            except FileExistsError:
                import time

                time.sleep(0.1)
        else:
            return None
        try:
            if signal_file.exists():
                content = signal_file.read_text(encoding="utf-8").strip()
                signal_file.unlink()
        finally:
            lock_dir.rmdir()

    return content if content else None


def _has_flock() -> bool:
    """Check if flock(1) or fcntl.flock is available."""
    import shutil

    return shutil.which("flock") is not None


# ---------------------------------------------------------------------------
# Lifecycle actions
# ---------------------------------------------------------------------------


def pause_user(runtime_dir: Path, reason: str = "user_requested") -> dict[str, Any]:
    """Write PAUSE_USER signal. Main loop will sleep-poll until RESUME or STOP_GRACEFUL."""
    write_lifecycle_signal(runtime_dir, "PAUSE_USER", reason)
    return {"action": "pause_user", "reason": reason, "status": "signal_sent"}


def resume(runtime_dir: Path) -> dict[str, Any]:
    """Write RESUME signal. Main loop will clear pause and continue."""
    write_lifecycle_signal(runtime_dir, "RESUME")
    return {"action": "resume", "status": "signal_sent"}


def stop_graceful(runtime_dir: Path, reason: str = "user_requested") -> dict[str, Any]:
    """Write STOP_GRACEFUL signal. Main loop will snapshot and exit cleanly."""
    write_lifecycle_signal(runtime_dir, "STOP_GRACEFUL", reason)
    return {"action": "stop_graceful", "reason": reason, "status": "signal_sent"}


def retry_story(
    runtime_dir: Path, story_id: str, reset_counter: bool = True
) -> dict[str, Any]:
    """Write RETRY_STORY signal. Main loop restores pre-story snapshot and re-executes."""
    write_lifecycle_signal(runtime_dir, "RETRY_STORY", story_id)
    return {"action": "retry_story", "story_id": story_id, "status": "signal_sent"}


def rollback_story(
    runtime_dir: Path, story_id: str
) -> dict[str, Any]:
    """Write ROLLBACK_STORY signal. Main loop restores snapshot and marks story pending."""
    write_lifecycle_signal(runtime_dir, "ROLLBACK_STORY", story_id)
    return {"action": "rollback_story", "story_id": story_id, "status": "signal_sent"}


def reset_session(
    runtime_dir: Path, project_dir: Path, keep_prd: bool = False
) -> dict[str, Any]:
    """Write RESET signal. Main loop wipes state and git-cleans project."""
    write_lifecycle_signal(runtime_dir, "RESET", str(keep_prd).lower())
    return {
        "action": "reset",
        "keep_prd": keep_prd,
        "project_dir": str(project_dir),
        "status": "signal_sent",
    }


# ---------------------------------------------------------------------------
# Story retry counter management
# ---------------------------------------------------------------------------

MAX_STORY_RETRIES = int(os.environ.get("RALPH_MAX_STORY_RETRIES", "3"))


def _read_session_state(state_file: Path) -> dict[str, Any]:
    if not state_file.exists():
        return {}
    try:
        return json.loads(state_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _write_session_state(state_file: Path, data: dict[str, Any]) -> None:
    tmp = state_file.with_suffix(state_file.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.rename(state_file)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def get_story_retry_count(state_file: Path, story_id: str) -> int:
    """Get the current retry count for a story."""
    data = _read_session_state(state_file)
    retries = data.get("storyRetries", {})
    return retries.get(story_id, 0)


def increment_story_retry(state_file: Path, story_id: str) -> int:
    """Increment retry count for a story and return the new count."""
    data = _read_session_state(state_file)
    retries = data.get("storyRetries", {})
    new_count = retries.get(story_id, 0) + 1
    retries[story_id] = new_count
    data["storyRetries"] = retries
    _write_session_state(state_file, data)
    return new_count


def reset_story_retry(state_file: Path, story_id: str) -> None:
    """Clear retry count for a story (on successful completion)."""
    data = _read_session_state(state_file)
    retries = data.get("storyRetries", {})
    retries.pop(story_id, None)
    data["storyRetries"] = retries
    _write_session_state(state_file, data)


def get_max_story_retries() -> int:
    """Get the configured max retries per story."""
    return MAX_STORY_RETRIES


# ---------------------------------------------------------------------------
# Pre-story snapshot management (called from ralph-state.sh via cli.py)
# ---------------------------------------------------------------------------


def snapshot_pre_story(
    state_file: Path, project_dir: Path, story_id: str
) -> dict[str, Any]:
    """Create a git stash for the pre-story working tree state.

    Returns stash info to be recorded in session state.
    """
    import subprocess

    project_dir = project_dir.resolve()
    if not project_dir.exists():
        return {"ok": False, "error": "project_dir not found", "story_id": story_id}

    stash_msg = f"ralph-pre-story-{story_id}"
    result = subprocess.run(
        ["git", "-C", str(project_dir), "stash", "push", "--include-untracked", "-m", stash_msg],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return {"ok": False, "error": result.stderr.strip(), "story_id": story_id}

    # Get the stash hash
    hash_result = subprocess.run(
        ["git", "-C", str(project_dir), "stash", "list", "--format=%H", "-1"],
        capture_output=True, text=True,
    )
    stash_hash = hash_result.stdout.strip() if hash_result.returncode == 0 else ""

    # Record in session state
    data = _read_session_state(state_file)
    snapshots = data.get("preStorySnapshots", {})
    snapshots[story_id] = {
        "stashId": stash_hash,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    data["preStorySnapshots"] = snapshots
    _write_session_state(state_file, data)

    return {"ok": True, "story_id": story_id, "stash_id": stash_hash}


def restore_pre_story(
    state_file: Path, project_dir: Path, story_id: str, prd_file: Path | None = None
) -> dict[str, Any]:
    """Restore the pre-story working tree snapshot by popping the git stash.

    Marks story pass=false in prd.json if provided.
    """
    import subprocess

    data = _read_session_state(state_file)
    snapshots = data.get("preStorySnapshots", {})
    snapshot = snapshots.get(story_id)

    if not snapshot:
        return {"ok": False, "error": f"no pre-story snapshot for {story_id}", "story_id": story_id}

    stash_id = snapshot.get("stashId", "")
    if not stash_id:
        return {"ok": False, "error": f"empty stash id for {story_id}", "story_id": story_id}

    # Verify stash exists
    hash_result = subprocess.run(
        ["git", "-C", str(project_dir), "stash", "list", "--format=%H"],
        capture_output=True, text=True,
    )
    existing_hashes = hash_result.stdout.strip().split("\n") if hash_result.stdout.strip() else []
    if stash_id not in existing_hashes:
        # Stash is gone — clean up the record
        snapshots.pop(story_id, None)
        data["preStorySnapshots"] = snapshots
        _write_session_state(state_file, data)
        return {"ok": False, "error": f"stash {stash_id} no longer exists", "story_id": story_id}

    # Pop the stash
    result = subprocess.run(
        ["git", "-C", str(project_dir), "stash", "pop", stash_id, "--quiet"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return {"ok": False, "error": result.stderr.strip(), "story_id": story_id}

    # Clean up snapshot record
    snapshots.pop(story_id, None)
    data["preStorySnapshots"] = snapshots

    # Reset retry counter
    retries = data.get("storyRetries", {})
    retries.pop(story_id, None)
    data["storyRetries"] = retries

    _write_session_state(state_file, data)

    # Mark story as pending in prd.json
    if prd_file and prd_file.exists():
        try:
            prd = json.loads(prd_file.read_text(encoding="utf-8"))
            for s in prd.get("userStories", []):
                if s.get("id") == story_id:
                    s["passes"] = False
                    break
            tmp_prd = prd_file.with_suffix(prd_file.suffix + ".tmp")
            tmp_prd.write_text(json.dumps(prd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp_prd.rename(prd_file)
        except (json.JSONDecodeError, OSError):
            pass

    return {"ok": True, "story_id": story_id, "stash_id": stash_id}


def discard_pre_story_snapshot(
    state_file: Path, project_dir: Path, story_id: str
) -> dict[str, Any]:
    """Drop the pre-story git stash after story completion (pass or skip)."""
    import subprocess

    data = _read_session_state(state_file)
    snapshots = data.get("preStorySnapshots", {})
    snapshot = snapshots.pop(story_id, None)
    data["preStorySnapshots"] = snapshots
    _write_session_state(state_file, data)

    if snapshot and snapshot.get("stashId"):
        stash_id = snapshot["stashId"]
        subprocess.run(
            ["git", "-C", str(project_dir), "stash", "drop", stash_id, "--quiet"],
            capture_output=True,
        )

    return {"ok": True, "story_id": story_id}


def cleanup_orphan_snapshots(
    state_file: Path, project_dir: Path
) -> dict[str, Any]:
    """Drop any pre-story stashes that have no matching session state record (self-heal)."""
    import subprocess

    # List all ralph-pre-story stashes
    result = subprocess.run(
        ["git", "-C", str(project_dir), "stash", "list", "--format=%H %s"],
        capture_output=True, text=True,
    )
    cleaned = 0
    for line in result.stdout.strip().split("\n"):
        if "ralph-pre-story-" in line:
            parts = line.split(" ", 1)
            if parts:
                stash_hash = parts[0]
                subprocess.run(
                    ["git", "-C", str(project_dir), "stash", "drop", stash_hash, "--quiet"],
                    capture_output=True,
                )
                cleaned += 1

    return {"ok": True, "cleaned_orphans": cleaned}


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Ralph lifecycle control")
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("pause")
    p.add_argument("runtime_dir")
    p.add_argument("--reason", default="user_requested")

    p = sub.add_parser("resume")
    p.add_argument("runtime_dir")

    p = sub.add_parser("stop")
    p.add_argument("runtime_dir")
    p.add_argument("--reason", default="user_requested")

    p = sub.add_parser("retry")
    p.add_argument("runtime_dir")
    p.add_argument("story_id")

    p = sub.add_parser("rollback")
    p.add_argument("runtime_dir")
    p.add_argument("story_id")

    p = sub.add_parser("reset")
    p.add_argument("runtime_dir")
    p.add_argument("project_dir")
    p.add_argument("--keep-prd", action="store_true")

    args = parser.parse_args()

    rt = Path(args.runtime_dir)
    if args.cmd == "pause":
        print(json.dumps(pause_user(rt, args.reason)))
    elif args.cmd == "resume":
        print(json.dumps(resume(rt)))
    elif args.cmd == "stop":
        print(json.dumps(stop_graceful(rt, args.reason)))
    elif args.cmd == "retry":
        print(json.dumps(retry_story(rt, args.story_id)))
    elif args.cmd == "rollback":
        print(json.dumps(rollback_story(rt, args.story_id)))
    elif args.cmd == "reset":
        print(json.dumps(reset_session(rt, Path(args.project_dir), args.keep_prd)))
