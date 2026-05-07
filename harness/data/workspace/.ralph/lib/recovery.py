"""Recovery engine — port of ralph-recovery.sh failure diagnosis and auto-fix.

Recovery Fallback Chain
-----------------------
Each failure type has a chain of recovery actions, indexed by attempt number.
If the primary action doesn't resolve the issue (consecutive failures), the
next action in the chain is tried automatically before giving up and skipping.

    timeout:     increased_timeout → simplify_and_commit → skip_story
    oom_kill:    clear_build_cache → clean_artifacts → simplify_and_commit
    crash:       retry_as_is → clear_build_cache → simplify_and_commit
    idle_loop:   simplify_and_commit → skip_story
    *:           retry_as_is → simplify_and_commit → skip_story
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import schemas
from .schemas import atomic_write_json

_PERMISSION_SAFE_DIRS = ["src", "backend/src", "frontend/src", "config", "scripts", "dist", "build"]
_PERMISSION_SAFE_GLOBS = ["*.json", "*.yaml", "*.yml", "*.env", "*.toml"]


def _fix_permissions(project_dir: Path) -> None:
    """Fix permissions on specific known problem directories only.

    Whitelist approach: never touches .git/, node_modules/, or other
    sensitive directories.
    """
    for subdir in _PERMISSION_SAFE_DIRS:
        target = project_dir / subdir
        if target.exists():
            subprocess.run(
                ["chmod", "-R", "u+rw", str(target)],
                capture_output=True,
            )
    for pattern in _PERMISSION_SAFE_GLOBS:
        for f in project_dir.glob(pattern):
            subprocess.run(["chmod", "u+rw", str(f)], capture_output=True)


RECOVERY_MAX_ATTEMPTS = 3
TIMEOUT_CAP = 3600  # 1 hour

# Per-failure-type fallback chains indexed by attempt_number (0 = primary, 1+ = escalation)
_FALLBACK_CHAINS: dict[str, list[str]] = {
    "timeout": ["increased_timeout", "simplify_and_commit", "skip_story"],
    "oom_kill": ["clear_build_cache", "clean_artifacts", "simplify_and_commit"],
    "crash": ["retry_as_is", "clear_build_cache", "simplify_and_commit"],
    "missing_dependency": ["reinstall_deps", "clear_build_cache", "simplify_and_commit"],
    "disk_full": ["clean_artifacts", "clear_build_cache", "simplify_and_commit"],
    "port_in_use": ["kill_port_holder", "clear_build_cache", "simplify_and_commit"],
    "permission_denied": ["fix_permissions", "simplify_and_commit", "skip_story"],
    "idle_loop": ["simplify_and_commit", "skip_story"],
    "unknown": ["retry_as_is", "simplify_and_commit", "skip_story"],
}

_DEFAULT_CHAIN = ["retry_as_is", "simplify_and_commit", "skip_story"]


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


def _count_failures_for_story(state_path: Path, story_id: str) -> int:
    """Count how many failures this story has accumulated."""
    try:
        from .state import load_state
        state = load_state(state_path)
        return sum(1 for e in state.failure_history if e.story_id == story_id)
    except Exception:
        return 0


def _update_last_failure_recovery_action(state_path: Path, action: str) -> None:
    """Write back the resolved recovery_action to the last FailureEntry."""
    try:
        from .state import load_state, save_state
        state = load_state(state_path)
        if state.failure_history:
            state.failure_history[-1].recovery_action = action
            save_state(state_path, state)
    except Exception:
        pass  # best-effort: don't let write-back failure block recovery


def resolve_recovery_action(
    failure_type: str,
    state_path: Path,
    story_id: str,
    recovery_path: Path | None = None,
) -> str:
    """Resolve recovery action using the fallback chain based on attempt count.

    Primary action = chain[0] (first attempt).
    Secondary     = chain[1] (first retry).
    Tertiary      = chain[2] (last attempt before skip).

    When RALPH_RECOVERY_TRACKING is enabled and outcomes exist, filters out
    consistently wasteful actions and prefers high-success-rate ones.

    Returns one of: increased_timeout, clear_build_cache, reinstall_deps,
                    clean_artifacts, kill_port_holder, fix_permissions,
                    simplify_and_commit, retry_as_is, skip_story
    """
    chain = _FALLBACK_CHAINS.get(failure_type, _DEFAULT_CHAIN)

    # Outcome-aware chain adjustment
    outcomes: dict[str, schemas.RecoveryOutcome] = {}
    if recovery_path and recovery_path.exists():
        if os.environ.get("RALPH_RECOVERY_TRACKING", "true").lower() not in ("false", "0", "no"):
            try:
                config = schemas.RecoveryConfig.from_file(recovery_path)
                outcomes = config.recovery_outcomes
            except Exception:
                pass

    if outcomes:
        filtered = []
        for action in chain:
            key = f"{failure_type}:{action}"
            outcome = outcomes.get(key)
            if outcome and outcome.applied >= 3 and outcome.wasted > outcome.applied * 0.6:
                continue
            filtered.append(action)
        chain = filtered if filtered else _FALLBACK_CHAINS.get(failure_type, _DEFAULT_CHAIN)

        if len(chain) > 1:
            def _success_rate(action: str) -> float:
                o = outcomes.get(f"{failure_type}:{action}")
                if not o or o.applied == 0:
                    return 0.5
                return o.resolved / o.applied
            chain = sorted(chain, key=_success_rate, reverse=True)

    prev_count = _count_failures_for_story(state_path, story_id)

    # Index into the chain by previous attempt count (capped at last entry)
    idx = min(prev_count, len(chain) - 1)
    return chain[idx]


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
    return config.timeout_override_counts.get(story_id, 0)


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

    # Track override count (persisted as proper schema field)
    if recovery_path.exists():
        config = schemas.RecoveryConfig.from_file(recovery_path)
    else:
        config = schemas.RecoveryConfig(project=recovery_path.parent.name)
    config.timeout_override_counts[story_id] = config.timeout_override_counts.get(story_id, 0) + 1
    config.to_file(recovery_path)

    return ("increased_timeout", new_timeout)


def _discover_cache_dirs(project_dir: Path) -> list[Path]:
    """Dynamically discover cache/artifact directories under the project."""
    cache_dir_names = {".cache", ".vite", ".turbo", ".next", ".expo", "dist", "build", ".output", "target"}
    found: list[Path] = []
    for subdir in project_dir.iterdir():
        if not subdir.is_dir() or subdir.name.startswith("."):
            continue
        for d in subdir.iterdir():
            if d.is_dir() and d.name in cache_dir_names:
                found.append(d)
    # Also check project root level
    for d in project_dir.iterdir():
        if d.is_dir() and d.name in cache_dir_names:
            found.append(d)
    return found


def _discover_pkg_dirs(project_dir: Path) -> list[tuple[Path, str]]:
    """Dynamically discover package directories and their package manager.

    Returns list of (directory, manager) tuples where manager is
    'npm', 'yarn', or 'pnpm'.
    """
    found: list[tuple[Path, str]] = []
    for subdir in project_dir.iterdir():
        if not subdir.is_dir():
            continue
        pkg_json = subdir / "package.json"
        if not pkg_json.exists():
            continue
        # Detect package manager from lock files
        if (subdir / "pnpm-lock.yaml").exists():
            found.append((subdir, "pnpm"))
        elif (subdir / "yarn.lock").exists():
            found.append((subdir, "yarn"))
        else:
            found.append((subdir, "npm"))
    # Check project root too
    root_pkg = project_dir / "package.json"
    if root_pkg.exists():
        if (project_dir / "pnpm-lock.yaml").exists():
            found.append((project_dir, "pnpm"))
        elif (project_dir / "yarn.lock").exists():
            found.append((project_dir, "yarn"))
        else:
            found.append((project_dir, "npm"))
    return found


def _discover_dev_ports() -> list[int]:
    """Discover dev server ports from env or defaults.

    Checks HARNESS_DEV_PORTS env var first (comma-separated),
    then falls back to common defaults.
    """
    env_ports = os.environ.get("HARNESS_DEV_PORTS", "")
    if env_ports:
        try:
            return [int(p.strip()) for p in env_ports.split(",") if p.strip()]
        except ValueError:
            pass
    return [3000, 5173]


def recover_oom_kill(project_dir: Path) -> str:
    """Clear build caches (dynamically discovered)."""
    for p in _discover_cache_dirs(project_dir):
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    return "clear_build_cache"


def recover_missing_dep(project_dir: Path) -> str:
    """Reinstall dependencies using auto-detected package manager."""
    for pkg_dir, manager in _discover_pkg_dirs(project_dir):
        cmd = {"npm": ["npm", "install"], "yarn": ["yarn", "install"], "pnpm": ["pnpm", "install"]}[manager]
        subprocess.run(cmd, cwd=pkg_dir, capture_output=True)
    return "reinstall_deps"


def recover_disk_full(project_dir: Path, ralph_dir: Path) -> str:
    """Clean build artifacts and logs (dynamically discovered)."""
    for p in _discover_cache_dirs(project_dir):
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    screenshots = project_dir / "screenshots"
    if screenshots.exists():
        shutil.rmtree(screenshots, ignore_errors=True)
    # Clean old logs (> 1 day)
    import time
    now = time.time()
    if ralph_dir.exists():
        for f in (ralph_dir / "logs").glob("ralph-*.log"):
            if now - f.stat().st_mtime > 86400:
                f.unlink(missing_ok=True)
    return "clean_artifacts"


def recover_port_in_use() -> str:
    """Kill processes on dev server ports (from env or defaults)."""
    for port in _discover_dev_ports():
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
    from .tz import now_dt

    if recovery_path.exists():
        config = schemas.RecoveryConfig.from_file(recovery_path)
    else:
        config = schemas.RecoveryConfig(project=recovery_path.parent.name)

    config.last_recovery = schemas.RecoveryRecord(
        story_id=story_id,
        action=action,
        output=output,
        timestamp=now_dt(),
        attempt_number=attempt,
    )
    config.total_recovery_count = (config.total_recovery_count or 0) + 1
    config.to_file(recovery_path)
    return config


def skip_story(story_id: str, state_path: Path,
               reason: str = "max_recovery_attempts_exceeded",
               prd_path: Path | None = None) -> schemas.SessionState:
    """Mark story as skipped. Delegates to state.skip_story (unified impl)."""
    from .state import skip_story as _skip_story
    return _skip_story(story_id, state_path, reason, prd_path)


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
                   f"Exceeded {failure.max_recovery_attempts} recovery attempts",
                   prd_path=ralph_dir / "state" / "prd.json")
        return "skip_story"

    # Restore working tree
    output = ""
    restored = st.restore_working_tree(state_path, project_dir)
    if not restored:
        output = " [warning] working-tree restore failed — proceeding with clean state"

    # Classify failure with fallback chain escalation
    failure_type = classify_failure(
        failure.exit_code, failure.last_output_lines,
    )
    action = resolve_recovery_action(
        failure_type, state_path, failure.story_id,
        recovery_path=ralph_dir / "diagnostics" / "recovery-config.json",
    )

    # --- skip_story is a terminal recovery action, not a retry ---
    if action == "skip_story":
        skip_story(failure.story_id, state_path,
                   f"fallback_chain: {failure_type} exhausted",
                   prd_path=ralph_dir / "state" / "prd.json")
        return "skip_story"

    # Apply recovery
    output = ""
    if action == "increased_timeout":
        timeout = failure.timeout_seconds or 900
        action, timeout = recover_timeout(
            failure.story_id, timeout, ralph_dir / "diagnostics" / "recovery-config.json",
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
        output = f"Killed processes on ports {','.join(str(p) for p in _discover_dev_ports())}"

    elif action == "fix_permissions":
        _fix_permissions(project_dir)
        output = "Fixed file permissions on project directories"

    elif action == "simplify_and_commit":
        recover_idle_loop(
            failure.story_id,
            progress_path or (ralph_dir / "state" / "progress.txt"),
        )
        output = "Wrote simplification guidance"

    else:
        output = "No specific fix identified — retrying as-is"

    # Record recovery
    record_recovery(
        ralph_dir / "diagnostics" / "recovery-config.json",
        failure.story_id, action, output, failure.attempt_number,
    )

    # Write back the resolved recovery_action to the state's failure_history
    # so it's never left as "pending" — enables downstream consumers to
    # inspect what was actually done for each failure entry.
    _update_last_failure_recovery_action(state_path, action)

    # Mark session as recovering
    st.mark_session_status(state_path, "recovering")

    return "recover_and_retry"


# ---------------------------------------------------------------------------
# Resume backoff management
# ---------------------------------------------------------------------------

_BACKOFF_DELAYS = [0, 300, 900, 1800, 3600]


def check_resume_backoff(recovery_path: Path) -> dict[str, Any]:
    """Check current backoff state from recovery-config.json.

    Returns {"consecutive": int, "delay_seconds": int, "next_attempt": str}.
    """
    if not recovery_path or not recovery_path.exists():
        return {"consecutive": 0, "delay_seconds": 0, "next_attempt": "now"}

    try:
        data = json.loads(recovery_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return {"consecutive": 0, "delay_seconds": 0, "next_attempt": "now"}

    consecutive = data.get("resumeBackoff", {}).get("consecutiveResumes", 0)
    idx = min(consecutive, len(_BACKOFF_DELAYS) - 1)
    delay = _BACKOFF_DELAYS[idx]

    return {
        "consecutive": consecutive,
        "delay_seconds": delay,
        "next_attempt": f"in {delay}s" if delay > 0 else "now",
    }


def update_resume_backoff(
    recovery_path: Path,
    consecutive: int,
    max_consecutive_resumes: int = 5,
) -> dict[str, Any]:
    """Update backoff counter in recovery-config.json.

    Returns {
        "consecutive": int,
        "delay_seconds": int,
        "last_resume_at": str,
        "next_allowed_at": str,
        "max_consecutive_resumes": int,
    }.
    """
    if not recovery_path:
        return {
            "consecutive": 0,
            "delay_seconds": 0,
            "last_resume_at": "",
            "next_allowed_at": "",
            "max_consecutive_resumes": max_consecutive_resumes,
        }

    data = {}
    if recovery_path.exists():
        try:
            data = json.loads(recovery_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, FileNotFoundError):
            data = {}

    idx = min(consecutive, len(_BACKOFF_DELAYS) - 1)
    delay = _BACKOFF_DELAYS[idx]

    # Use CST+8 to match existing bash behavior
    from datetime import datetime, timedelta, timezone

    cst8 = timezone(timedelta(hours=8))
    now = datetime.now(cst8)
    next_allowed = now + timedelta(seconds=delay)
    now_str = now.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    next_str = next_allowed.strftime("%Y-%m-%dT%H:%M:%S+08:00")

    data["resumeBackoff"] = {
        "consecutiveResumes": consecutive,
        "lastResumeAt": now_str,
        "nextAllowedAt": next_str,
        "maxConsecutiveResumes": max_consecutive_resumes,
    }
    # Remove legacy key to prevent drift
    data.pop("resume_backoff_consecutive", None)

    # Atomic write
    tmp = recovery_path.with_suffix(recovery_path.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.rename(recovery_path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise

    return {
        "consecutive": consecutive,
        "delay_seconds": delay,
        "last_resume_at": now_str,
        "next_allowed_at": next_str,
        "max_consecutive_resumes": max_consecutive_resumes,
    }


# ---------------------------------------------------------------------------
# Recovery outcome tracking
# ---------------------------------------------------------------------------


def record_recovery_outcome(
    recovery_path: Path,
    failure_type: str,
    action: str,
    success: bool,
) -> schemas.RecoveryConfig:
    """Record whether a recovery action resolved the failure.

    Called post-iteration: success=True if next iteration succeeds.
    """
    if os.environ.get("RALPH_RECOVERY_TRACKING", "true").lower() in ("false", "0", "no"):
        if recovery_path.exists():
            return schemas.RecoveryConfig.from_file(recovery_path)
        return schemas.RecoveryConfig()

    key = f"{failure_type}:{action}"
    if recovery_path.exists():
        config = schemas.RecoveryConfig.from_file(recovery_path)
    else:
        config = schemas.RecoveryConfig(project=recovery_path.parent.name)

    outcome = config.recovery_outcomes.get(key, schemas.RecoveryOutcome())
    outcome.applied += 1
    if success:
        outcome.resolved += 1
    else:
        outcome.wasted += 1
    config.recovery_outcomes[key] = outcome
    config.to_file(recovery_path)
    return config


def get_last_recovery_info(recovery_path: Path) -> dict[str, Any]:
    """Return failure_type and action from the most recent recovery."""
    if not recovery_path.exists():
        return {"failure_type": "", "action": ""}
    try:
        config = schemas.RecoveryConfig.from_file(recovery_path)
        if config.last_recovery:
            return {"action": config.last_recovery.action}
    except Exception:
        pass
    return {"failure_type": "", "action": ""}
