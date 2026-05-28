"""Lifecycle module bridge, PID management, and resume-backoff checks."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from harness.dashboard.io import read_json


def get_lifecycle_module(templates_dir: Path | None):
    """Lazy-load the lifecycle Python module. Returns None if unavailable."""
    if templates_dir is None:
        return None
    try:
        lifecycle_dir = str(templates_dir / "lib")
        if lifecycle_dir not in sys.path:
            sys.path.insert(0, lifecycle_dir)
        import lifecycle  # type: ignore[import-untyped]
        return lifecycle
    except ImportError:
        return None


def get_ralph_pid(runtime_dir: Path) -> int | None:
    """Read and validate the Ralph PID file."""
    pid_file = runtime_dir / "state" / ".ralph-shell.pid"
    if not pid_file.exists():
        return None
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
        os.kill(pid, 0)
        return pid
    except (ValueError, OSError, ProcessLookupError):
        try:
            pid_file.unlink()
        except OSError:
            pass
        return None


def check_resume_backoff(runtime_dir: Path) -> dict[str, Any]:
    """Check if resume backoff is active. Returns {"blocked": bool, "reason": str, "retry_after": int}."""
    recovery_file = runtime_dir / "diagnostics" / "recovery-config.json"
    if not recovery_file.exists():
        return {"blocked": False, "reason": "", "retry_after": 0}

    try:
        data = json.loads(recovery_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"blocked": False, "reason": "", "retry_after": 0}

    backoff = data.get("resumeBackoff", {})
    consecutive = backoff.get("consecutiveResumes", 0)
    max_resumes = backoff.get("maxConsecutiveResumes", 5)
    next_allowed = backoff.get("nextAllowedAt", "")

    if consecutive >= max_resumes:
        return {
            "blocked": True,
            "reason": f"{consecutive} consecutive resumes exceeded max {max_resumes} — manual intervention required",
            "retry_after": -1,
        }

    if next_allowed:
        try:
            na = datetime.fromisoformat(next_allowed)
            now = datetime.now(na.tzinfo or timezone(timedelta(hours=8)))
            if now < na:
                wait = int((na - now).total_seconds())
                return {
                    "blocked": True,
                    "reason": f"Resume backoff active: {wait}s remaining ({consecutive}/{max_resumes} consecutive resumes)",
                    "retry_after": wait,
                }
        except (ValueError, TypeError):
            pass

    return {"blocked": False, "reason": "", "retry_after": 0}


def read_phases(runtime_dir: Path) -> list[dict[str, Any]]:
    """Read manifest.json and archives to build phase status list."""
    manifest_path = runtime_dir / "phases" / "manifest.json"
    if not manifest_path.exists():
        proj_dir = runtime_dir.parent
        manifest_path = proj_dir / "manifest.json"
        if not manifest_path.exists():
            return []

    manifest = read_json(manifest_path, {})
    phases = manifest.get("phases", [])
    if not phases:
        return []

    last_completed = manifest.get("lastCompletedPhase", 0)
    current_phase = manifest.get("currentPhase", last_completed + 1)

    result: list[dict[str, Any]] = []
    for p in phases:
        phase_num = p.get("number", p.get("phase", 0))
        phase_id = p.get("id", f"phase-{phase_num}")
        title = p.get("title", p.get("name", "Untitled"))
        branch = p.get("branchName", p.get("branch_name", "agent/untitled"))
        description = p.get("description", p.get("goal", ""))

        if phase_num <= last_completed:
            status = "done"
        elif phase_num == current_phase:
            status = "in_progress"
        else:
            status = "pending"

        failure_file = runtime_dir / "phases" / f"phase-failure-{phase_num}.json"
        if failure_file.exists():
            failure_data = read_json(failure_file, {})
            if failure_data.get("failed"):
                status = "failed"

        story_count = 0
        archive_dir = runtime_dir / "archives"
        if archive_dir.is_dir():
            for date_dir in sorted(archive_dir.iterdir()):
                if not date_dir.is_dir():
                    continue
                for entry in date_dir.iterdir():
                    if entry.is_dir() and entry.name.startswith(f"phase-{phase_num}-"):
                        prd_file = entry / "prd.json"
                        if prd_file.exists():
                            prd = read_json(prd_file, {})
                            story_count = len(prd.get("userStories", []))
                        break

        if story_count == 0:
            phase_prd = runtime_dir / "phases" / f"phase-{phase_num}-prd.json"
            if phase_prd.exists():
                prd = read_json(phase_prd, {})
                story_count = len(prd.get("userStories", []))

        result.append({
            "number": phase_num,
            "id": phase_id,
            "title": title,
            "branch": branch,
            "description": description,
            "status": status,
            "story_count": story_count,
        })

    return result


def read_context_history(runtime_dir: Path, limit: int = 50) -> list[dict[str, Any]]:
    """Read context-history.jsonl and return parsed entries."""
    history_path = runtime_dir / "diagnostics" / "context-history.jsonl"
    if not history_path.exists():
        return []

    entries: list[dict[str, Any]] = []
    try:
        with history_path.open("r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return []

    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
            entries.append(entry)
        except json.JSONDecodeError:
            continue

    return entries
