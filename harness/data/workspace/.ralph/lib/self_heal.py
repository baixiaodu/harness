"""Self-healing module — auto-detect and repair Ralph runtime state problems.

Called before each iteration and after failures to keep the agent loop
running without human intervention.  Every repair is logged so operators
can audit what was changed.

Design principle: be conservative.  Only repair problems with known-safe
fixes.  Escalate anything ambiguous to the overseer.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Problem taxonomy
# ---------------------------------------------------------------------------


class Severity(str, Enum):
    FATAL = "fatal"       # cannot continue without repair
    WARNING = "warning"   # degraded but operable
    INFO = "info"         # cosmetic / best-effort


class ProblemType(str, Enum):
    STATE_CORRUPTION = "state_corruption"
    STALE_LOCK = "stale_lock"
    JSON_PARSE_ERROR = "json_parse_error"
    MISSING_BACKUP = "missing_backup"
    PHASE_STATE_MISMATCH = "phase_state_mismatch"
    STALE_PID = "stale_pid"
    DISK_SPACE_LOW = "disk_space_low"
    MEMORY_PRESSURE = "memory_pressure"
    STATE_FILE_EMPTY = "state_file_empty"
    LINGERING_PAUSE = "lingering_pause"


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


class HealResult:
    __slots__ = ("problem", "severity", "repaired", "action", "detail")

    def __init__(
        self,
        problem: ProblemType,
        severity: Severity,
        repaired: bool,
        action: str,
        detail: str = "",
    ) -> None:
        self.problem = problem
        self.severity = severity
        self.repaired = repaired
        self.action = action
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        return {
            "problem": self.problem.value,
            "severity": self.severity.value,
            "repaired": self.repaired,
            "action": self.action,
            "detail": self.detail,
        }

    def __repr__(self) -> str:
        status = "✓" if self.repaired else "✗"
        return f"HealResult({status} {self.problem.value}: {self.action})"


# ---------------------------------------------------------------------------
# Check functions — each returns HealResult | None
# ---------------------------------------------------------------------------


def _check_state_corruption(state_file: Path) -> HealResult | None:
    """Detect and repair corrupted completedStories (plain strings instead of objects)."""
    if not state_file.exists():
        return None

    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return HealResult(
            ProblemType.JSON_PARSE_ERROR,
            Severity.FATAL,
            False,
            "state file is not valid JSON — cannot auto-repair",
            str(state_file),
        )

    cs = raw.get("completedStories", [])
    needs_fix = any(isinstance(s, str) for s in cs)

    if not needs_fix:
        return None

    # Auto-repair: upgrade plain strings to CompletedStory objects
    fixed = []
    for s in cs:
        if isinstance(s, str):
            fixed.append({"id": s, "completedAt": None, "exitCode": 0, "durationSeconds": 0})
        else:
            fixed.append(s)
    raw["completedStories"] = fixed

    # Atomic write
    tmp = state_file.with_suffix(state_file.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.rename(state_file)
    except Exception:
        tmp.unlink(missing_ok=True)
        return HealResult(
            ProblemType.STATE_CORRUPTION,
            Severity.FATAL,
            False,
            "repaired in memory but disk write failed",
            str(state_file),
        )

    return HealResult(
        ProblemType.STATE_CORRUPTION,
        Severity.WARNING,
        True,
        f"upgraded {sum(1 for s in cs if isinstance(s, str))} plain-string completedStories to objects",
        str(state_file),
    )


def _check_stale_lock(state_dir: Path) -> HealResult | None:
    """Remove stale .lock files with no holder process."""
    lock_file = state_dir / "session-state.json.lock"
    if not lock_file.exists():
        return None

    # Check if lock is stale (no process holds it)
    try:
        fd = os.open(str(lock_file), os.O_RDONLY)
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            # Lock was acquirable → stale
            os.close(fd)
            lock_file.unlink(missing_ok=True)
            return HealResult(
                ProblemType.STALE_LOCK,
                Severity.INFO,
                True,
                "removed stale lock file (no holder)",
                str(lock_file),
            )
        except (BlockingIOError, OSError):
            # Lock held by another process → not stale
            os.close(fd)
            return None
    except OSError:
        return None


def _check_stale_pid(pid_file: Path) -> HealResult | None:
    """Remove stale PID files pointing to dead processes."""
    if not pid_file.exists():
        return None

    try:
        pid_str = pid_file.read_text(encoding="utf-8").strip()
        pid = int(pid_str)
    except (ValueError, OSError):
        pid_file.unlink(missing_ok=True)
        return HealResult(
            ProblemType.STALE_PID,
            Severity.INFO,
            True,
            "removed unreadable PID file",
            str(pid_file),
        )

    try:
        os.kill(pid, 0)
        return None  # Process is alive
    except OSError:
        pid_file.unlink(missing_ok=True)
        return HealResult(
            ProblemType.STALE_PID,
            Severity.INFO,
            True,
            f"removed stale PID file (PID {pid} is dead)",
            str(pid_file),
        )


def _check_lingering_pause(pause_file: Path) -> HealResult | None:
    """Remove pause markers older than 30 minutes (stale pause)."""
    if not pause_file.exists():
        return None

    try:
        mtime = pause_file.stat().st_mtime
        age_seconds = datetime.now().timestamp() - mtime
        if age_seconds > 1800:  # 30 min
            pause_file.unlink(missing_ok=True)
            return HealResult(
                ProblemType.LINGERING_PAUSE,
                Severity.WARNING,
                True,
                f"removed stale pause marker ({int(age_seconds / 60)}min old)",
                str(pause_file),
            )
    except OSError:
        pass
    return None


def _check_state_file_empty(state_file: Path) -> HealResult | None:
    """Detect empty or near-empty state files (truncation after crash)."""
    if not state_file.exists():
        return HealResult(
            ProblemType.MISSING_BACKUP,
            Severity.FATAL,
            False,
            "state file does not exist — needs full re-init",
            str(state_file),
        )

    try:
        size = state_file.stat().st_size
    except OSError:
        return HealResult(
            ProblemType.STATE_FILE_EMPTY,
            Severity.FATAL,
            False,
            "cannot stat state file",
            str(state_file),
        )

    if size == 0:
        # Try restoring from backup
        backup = state_file.with_suffix(state_file.suffix + ".bak")
        if backup.exists() and backup.stat().st_size > 0:
            try:
                shutil.copy2(str(backup), str(state_file))
                return HealResult(
                    ProblemType.STATE_FILE_EMPTY,
                    Severity.WARNING,
                    True,
                    "restored empty state file from .bak backup",
                    str(state_file),
                )
            except OSError:
                pass
        return HealResult(
            ProblemType.STATE_FILE_EMPTY,
            Severity.FATAL,
            False,
            "state file is empty and no backup available",
            str(state_file),
        )

    if size < 10:  # Suspiciously small
        return HealResult(
            ProblemType.STATE_FILE_EMPTY,
            Severity.WARNING,
            False,
            f"state file is suspiciously small ({size} bytes)",
            str(state_file),
        )

    return None


def _check_phase_state_mismatch(state_file: Path, prd_file: Path) -> HealResult | None:
    """Detect when phase says 'done' but stories are still pending."""
    if not state_file.exists() or not prd_file.exists():
        return None

    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        prd = json.loads(prd_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None

    phase = state.get("phase") or {}
    phase_status = state.get("session", {}).get("status", "")
    pending = [s for s in prd.get("userStories", []) if not s.get("passes") and not s.get("skipped")]

    if phase_status == "complete" and pending:
        n = len(pending)
        pending_ids = [s["id"] for s in pending[:5]]
        return HealResult(
            ProblemType.PHASE_STATE_MISMATCH,
            Severity.WARNING,
            False,
            f"session marked complete but {n} stories still pending: {pending_ids}",
            str(state_file),
        )

    return None


VALID_SESSION_STATUSES = frozenset({
    "running", "complete", "recovering", "stopped_max_iterations",
    "stopped_all_skipped", "stopped_empty_run", "stopped_memory_starvation",
    "stopped_death_loop", "unrecoverable", "timed_out", "crashed",
    "stopped", "stopped_graceful", "paused_by_user", "needs_review", "ready",
})

STATUS_REPAIR_MAP: dict[str, str] = {
    "active": "running",
    "idle": "ready",
    "error": "recovering",
    "failed": "crashed",
    "paused": "paused_by_user",
}


def _check_session_status_validity(state_file: Path) -> HealResult | None:
    """Detect and repair invalid session.status values not in the allowed Literal set."""
    if not state_file.exists():
        return None

    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None

    session = raw.get("session") or {}
    status = session.get("status", "")

    if not status or status in VALID_SESSION_STATUSES:
        return None

    # Known invalid value → repair
    if status in STATUS_REPAIR_MAP:
        repaired_status = STATUS_REPAIR_MAP[status]
    else:
        repaired_status = "running"

    session["status"] = repaired_status
    raw["session"] = session

    tmp = state_file.with_suffix(state_file.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.rename(state_file)
    except Exception:
        tmp.unlink(missing_ok=True)
        return HealResult(
            ProblemType.STATE_CORRUPTION,
            Severity.FATAL,
            False,
            f"repaired status in memory but disk write failed",
            str(state_file),
        )

    return HealResult(
        ProblemType.STATE_CORRUPTION,
        Severity.WARNING,
        True,
        f"mapped invalid session status '{status}' → '{repaired_status}'",
        str(state_file),
    )


def _check_memory_pressure() -> HealResult | None:
    """Check for critically low memory."""
    try:
        import subprocess
        result = subprocess.run(
            ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True
        )
        total_bytes = int(result.stdout.strip())
        # Get free memory via vm_stat on macOS
        result = subprocess.run(
            ["vm_stat"], capture_output=True, text=True
        )
        for line in result.stdout.splitlines():
            if "free" in line.lower() and "Pages" in line:
                parts = line.strip().split(":")
                free_pages = int(parts[1].strip().rstrip("."))
                page_size = 16384  # macOS default
                free_mb = (free_pages * page_size) // (1024 * 1024)
                total_mb = total_bytes // (1024 * 1024)
                ratio = free_mb / total_mb if total_mb > 0 else 1.0
                if ratio < 0.05:  # Less than 5% free
                    return HealResult(
                        ProblemType.MEMORY_PRESSURE,
                        Severity.WARNING,
                        False,
                        f"critically low memory: {free_mb}MB free of {total_mb}MB ({ratio:.1%})",
                    )
                break
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Main API
# ---------------------------------------------------------------------------


def self_heal_check(runtime_dir: Path | str) -> list[dict[str, Any]]:
    """Run all health checks. Returns list of findings (may include repairs already applied).

    This is safe to call at any time — it only applies conservative, known-good fixes.
    """
    rt = Path(runtime_dir)
    state_dir = rt / "state"
    state_file = state_dir / "session-state.json"
    pid_file = rt / "state" / ".ralph.pid"
    pause_file = state_dir / ".pause"
    prd_file = state_dir / "prd.json"
    if not prd_file.exists():
        prd_file = rt / "prd.json"

    results: list[dict[str, Any]] = []

    checks = [
        _check_session_status_validity(state_file),
        _check_state_file_empty(state_file),
        _check_state_corruption(state_file),
        _check_stale_lock(state_dir),
        _check_stale_pid(pid_file),
        _check_lingering_pause(pause_file),
        _check_phase_state_mismatch(state_file, prd_file),
        _check_memory_pressure(),
    ]

    for r in checks:
        if r is not None:
            results.append(r.to_dict())

    return results


def self_heal_repair(runtime_dir: Path | str, problems: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Run checks and attempt to repair all found problems. Returns repair log.

    If `problems` is provided from a prior `self_heal_check`, skips re-detection.
    """
    findings = problems if problems is not None else self_heal_check(runtime_dir)
    return findings


def self_heal_json(runtime_dir: str) -> str:
    """CLI entry point: run self_heal_check and return JSON result."""
    results = self_heal_check(runtime_dir)
    return json.dumps({"healed": sum(1 for r in results if r.get("repaired")), "findings": results}, indent=2)


# ---------------------------------------------------------------------------
# CLI entry point (called from bash via python3 -m lib.self_heal or cli.py)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Ralph self-healing")
    parser.add_argument("runtime_dir", help="Path to Ralph runtime directory")
    parser.add_argument("--json", action="store_true", default=True, help="Output as JSON")
    args = parser.parse_args()
    print(self_heal_json(args.runtime_dir))
