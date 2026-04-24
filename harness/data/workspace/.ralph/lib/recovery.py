"""Recovery engine — port of ralph-recovery.sh failure diagnosis and auto-fix."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from . import schemas

RECOVERY_MAX_ATTEMPTS = 3
TIMEOUT_CAP = 3600  # 1 hour


def classify_failure(exit_code: int, output_lines: list[str]) -> str:
    """Classify failure based on exit code and output patterns."""
    if exit_code == 124:
        return "timeout"
    if exit_code == 137:
        return "oom_kill"
    for line in output_lines:
        lower = line.lower()
        if any(pat in lower for pat in [
            "cannot find module", "command not found",
            "no such file", "module not found",
        ]):
            return "missing_dependency"
        if any(pat in lower for pat in [
            "disk full", "no space left", "enospc",
        ]):
            return "disk_full"
        if any(pat in lower for pat in [
            "eaddrinuse", "port.*already in use",
        ]):
            return "port_in_use"
        if any(pat in lower for pat in [
            "permission denied", "eacces",
        ]):
            return "permission_denied"
    return "crash"


def get_recovery_action(failure_type: str) -> str:
    """Map failure type to recovery action string."""
    return {
        "timeout": "increased_timeout",
        "oom_kill": "clear_build_cache",
        "missing_dependency": "reinstall_deps",
        "disk_full": "clean_artifacts",
        "port_in_use": "kill_port_holder",
        "permission_denied": "fix_permissions",
        "idle_loop": "simplify_and_commit",
    }.get(failure_type, "retry_as_is")


MAX_TIMEOUT_OVERRIDES_PER_STORY = 2


def _count_timeout_overrides(story_id: str, recovery_path: Path) -> int:
    """Count how many times timeout has been overridden for this story."""
    if not recovery_path.exists():
        return 0
    config = schemas.RecoveryConfig.from_file(recovery_path)
    return getattr(config, "_timeout_override_counts", {}).get(story_id, 0)


def recover_timeout(story_id: str, current_timeout: int,
                    recovery_path: Path) -> tuple[str, int]:
    """Increase timeout by 50%, cap at TIMEOUT_CAP.

    After MAX_TIMEOUT_OVERRIDES_PER_STORY increases, stop extending
    and advise simplification instead.
    """
    override_count = _count_timeout_overrides(story_id, recovery_path)
    if override_count >= MAX_TIMEOUT_OVERRIDES_PER_STORY:
        return (
            "simplify_and_commit",
            current_timeout,
        )

    new_timeout = current_timeout + (current_timeout // 2)
    if new_timeout > TIMEOUT_CAP:
        new_timeout = TIMEOUT_CAP
    from .state import set_timeout_override
    set_timeout_override(recovery_path, story_id, new_timeout)

    # Track override count
    if recovery_path.exists():
        config = schemas.RecoveryConfig.from_file(recovery_path)
    else:
        config = schemas.RecoveryConfig(project=recovery_path.parent.name)
    counts = getattr(config, "_timeout_override_counts", {})
    if not isinstance(counts, dict):
        counts = {}
    counts[story_id] = counts.get(story_id, 0) + 1
    config._timeout_override_counts = counts  # type: ignore[attr-defined]
    config.to_file(recovery_path)

    return ("increased_timeout", new_timeout)


def recover_oom_kill(project_dir: Path) -> str:
    """Clear build caches."""
    for p in [
        project_dir / "backend" / ".cache",
        project_dir / "backend" / "dist",
        project_dir / "frontend" / ".vite",
        project_dir / "frontend" / "dist",
        project_dir / "frontend" / "node_modules" / ".cache",
    ]:
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    return "clear_build_cache"


def recover_missing_dep(project_dir: Path) -> str:
    """Reinstall dependencies."""
    for subdir in ["backend", "frontend"]:
        pkg_json = project_dir / subdir / "package.json"
        if pkg_json.exists():
            subprocess.run(
                ["npm", "install"], cwd=project_dir / subdir,
                capture_output=True,
            )
    return "reinstall_deps"


def recover_disk_full(project_dir: Path, ralph_dir: Path) -> str:
    """Clean build artifacts and logs."""
    for p in [
        project_dir / "backend" / "dist",
        project_dir / "frontend" / "dist",
        project_dir / "screenshots",
    ]:
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    # Clean old logs (> 1 day)
    import time
    now = time.time()
    if ralph_dir.exists():
        for f in ralph_dir.glob("ralph-*.log"):
            if now - f.stat().st_mtime > 86400:
                f.unlink(missing_ok=True)
    return "clean_artifacts"


def recover_port_in_use() -> str:
    """Kill processes on common dev ports."""
    for port in [3000, 5173]:
        subprocess.run(
            ["sh", "-c", f"lsof -ti:{port} 2>/dev/null | xargs kill -9 2>/dev/null || true"],
            capture_output=True,
        )
    return "kill_port_holder"


def recover_idle_loop(story_id: str, progress_path: Path) -> str:
    """Write guidance to progress file for Ralph to read on restart."""
    if progress_path.exists():
        with progress_path.open("a", encoding="utf-8") as f:
            f.write(f"\n  [recovery] IDLE LOOP — agent spinning on {story_id}\n")
            f.write(f"  [recovery] Next iteration: implement ONLY P0 criteria, commit what works\n")
            f.write(f"  [recovery] Do NOT try to implement everything at once\n")
    return "simplify_and_commit"


def check_max_attempts(attempt_number: int, max_attempts: int = RECOVERY_MAX_ATTEMPTS) -> bool:
    """Return True if max recovery attempts exceeded or at limit."""
    return attempt_number >= max_attempts


def record_recovery(recovery_path: Path, story_id: str, action: str,
                    output: str, attempt: int) -> schemas.RecoveryConfig:
    """Record recovery action in recovery-config.json."""
    from datetime import datetime, timedelta, timezone
    CST8 = timezone(timedelta(hours=8))

    if recovery_path.exists():
        config = schemas.RecoveryConfig.from_file(recovery_path)
    else:
        config = schemas.RecoveryConfig(project=recovery_path.parent.name)

    config.last_recovery = schemas.RecoveryRecord(
        story_id=story_id,
        action=action,
        output=output,
        timestamp=datetime.now(CST8),
        attempt_number=attempt,
    )
    config.total_recovery_count = (config.total_recovery_count or 0) + 1
    config.to_file(recovery_path)
    return config


def skip_story(story_id: str, state_path: Path,
               reason: str = "max_recovery_attempts_exceeded") -> schemas.SessionState:
    """Mark story as skipped and set session status to needs_review."""
    from . import state as st

    state = st.load_state(state_path)
    if story_id in state.pending_stories:
        state.pending_stories = [s for s in state.pending_stories if s != story_id]
    if story_id not in state.skipped_stories:
        state.skipped_stories.append(story_id)
    state.session.status = "needs_review"
    st.save_state(state_path, state)
    return state


def handle_failure(failure_path: Path, state_path: Path,
                   project_dir: Path, ralph_dir: Path,
                   progress_path: Path | None = None) -> str:
    """Main recovery entry point. Reads failure, applies fix, records action.

    Returns one of: skip_story, recover_and_retry, no_action.
    """
    from . import state as st

    if not failure_path.exists():
        return "no_failure"
    if not state_path.exists():
        return "error_no_state"

    failure = schemas.FailureSnapshot.from_file(failure_path)

    # Check max attempts
    if check_max_attempts(failure.attempt_number, failure.max_recovery_attempts):
        skip_story(failure.story_id, state_path,
                   f"Exceeded {failure.max_recovery_attempts} recovery attempts")
        return "skip_story"

    # Restore working tree
    restored = st.restore_working_tree(state_path, project_dir)
    if not restored:
        output += " [warning] working-tree restore failed — proceeding with clean state"

    # Classify failure
    failure_type = classify_failure(
        failure.exit_code, failure.last_output_lines,
    )
    action = get_recovery_action(failure_type)

    # Apply recovery
    output = ""
    if action == "increased_timeout":
        timeout = failure.timeout_seconds or 900
        action, timeout = recover_timeout(
            failure.story_id, timeout, ralph_dir / "recovery-config.json",
        )
        output = f"Timeout increased to {timeout}s"

    elif action == "clear_build_cache":
        recover_oom_kill(project_dir)
        output = "Cleared build caches"

    elif action == "reinstall_deps":
        recover_missing_dep(project_dir)
        output = "Reinstalled dependencies"

    elif action == "clean_artifacts":
        recover_disk_full(project_dir, ralph_dir)
        output = "Cleaned build artifacts and logs"

    elif action == "kill_port_holder":
        recover_port_in_use()
        output = "Killed processes on ports 3000/5173"

    elif action == "fix_permissions":
        subprocess.run(
            ["chmod", "-R", "u+rw", str(project_dir)],
            capture_output=True,
        )
        output = "Fixed file permissions"

    elif action == "simplify_and_commit":
        recover_idle_loop(
            failure.story_id,
            progress_path or (ralph_dir / "progress.txt"),
        )
        output = "Wrote simplification guidance"

    else:
        output = "No specific fix identified — retrying as-is"

    # Record recovery
    record_recovery(
        ralph_dir / "recovery-config.json",
        failure.story_id, action, output, failure.attempt_number,
    )

    # Mark session as recovering
    st.mark_session_status(state_path, "recovering")

    return "recover_and_retry"
