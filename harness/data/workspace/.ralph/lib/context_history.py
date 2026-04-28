"""Context history persistence for cross-iteration continuity.

Ralph uses ``claude --print`` for each iteration, which is a cold start.
This module mitigates the loss of context by:

1. Appending a concise entry to ``context-history.jsonl`` after each iteration.
2. Formatting the most recent N entries as markdown for prompt injection.

Entries are intentionally small (metadata + git diff summary) to avoid
token bloat while giving the agent awareness of recent attempts.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


HISTORY_FILE = "diagnostics/context-history.jsonl"
MAX_ENTRIES_DEFAULT = 3


def _now_iso() -> str:
    return datetime.now(CST8).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _git_diff_summary(project_dir: Path) -> dict[str, Any]:
    """Return a terse summary of uncommitted changes."""
    summary: dict[str, Any] = {"files": 0, "insertions": 0, "deletions": 0}
    if not project_dir.exists():
        return summary

    try:
        result = subprocess.run(
            ["git", "diff", "--stat", "HEAD", "--", "."],
            cwd=project_dir,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return summary

        lines = result.stdout.strip().splitlines()
        if not lines:
            return summary

        # Last line: " X files changed, Y insertions(+), Z deletions(-)"
        last = lines[-1]
        parts = last.split(",")
        for part in parts:
            part = part.strip()
            if "file" in part:
                summary["files"] = int(part.split()[0])
            elif "insertion" in part:
                summary["insertions"] = int(part.split()[0])
            elif "deletion" in part:
                summary["deletions"] = int(part.split()[0])

        # List changed files (max 10)
        summary["changed_files"] = [
            line.split("|")[0].strip()
            for line in lines[:-1]
            if "|" in line
        ][:10]
    except (subprocess.SubprocessError, ValueError):
        pass

    return summary


def _extract_key_decisions(output: str) -> list[str]:
    """Extract structured decisions from iteration output.

    Primary: parse ``DECISION: ... BECAUSE ... ALTERNATIVE ...`` lines.
    Fallback: heuristic keyword scan for legacy agents that don't emit structured format.
    """
    decisions: list[str] = []
    if not output:
        return decisions

    lines = output.strip().splitlines()

    # Primary: structured DECISION lines
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("DECISION:") or "DECISION:" in stripped:
            if stripped not in decisions:
                decisions.append(stripped)
        if len(decisions) >= 5:
            return decisions

    # Fallback: heuristic keyword scan (for agents without structured format)
    for line in lines[-20:]:
        lowered = line.lower()
        if any(
            keyword in lowered
            for keyword in [
                "decided",
                "conclusion",
                "fixed",
                "error:",
                "failed",
            ]
        ):
            stripped = line.strip()
            if stripped and stripped not in decisions:
                decisions.append(stripped)
        if len(decisions) >= 3:
            break

    return decisions


def append_context_entry(
    runtime_dir: Path,
    project_dir: Path,
    iteration: int,
    story_id: str,
    story_title: str,
    exit_code: int,
    output: str = "",
    duration_seconds: int = 0,
) -> Path:
    """Append a terse context entry to context-history.jsonl.

    Returns the path to the history file.
    """
    history_path = runtime_dir / HISTORY_FILE
    history_path.parent.mkdir(parents=True, exist_ok=True)

    entry = {
        "iteration": iteration,
        "story_id": story_id,
        "story_title": story_title,
        "exit_code": exit_code,
        "duration_seconds": duration_seconds,
        "timestamp": _now_iso(),
        "git_diff": _git_diff_summary(project_dir),
        "key_decisions": _extract_key_decisions(output),
    }

    with history_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    return history_path


def build_context_injection(runtime_dir: Path, max_entries: int = MAX_ENTRIES_DEFAULT) -> str:
    """Read the most recent entries and format them as markdown for prompt injection.

    Returns an empty string if no history exists.
    """
    history_path = runtime_dir / HISTORY_FILE
    if not history_path.exists():
        return ""

    lines = history_path.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        return ""

    recent = lines[-max_entries:]
    entries = []
    for line in recent:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    if not entries:
        return ""

    parts = ["", "## Recent Iteration History", ""]
    for e in entries:
        parts.append(
            f"- **Iteration {e.get('iteration', '?')}** — "
            f"story `{e.get('story_id', '?')}` ({e.get('story_title', '')}) — "
            f"exit {e.get('exit_code', '?')}, {e.get('duration_seconds', 0)}s"
        )
        git_diff = e.get("git_diff", {})
        if git_diff.get("files", 0) > 0:
            parts.append(
                f"  - Files changed: {git_diff['files']} "
                f"(+{git_diff.get('insertions', 0)}/-{git_diff.get('deletions', 0)})"
            )
            changed = git_diff.get("changed_files", [])
            if changed:
                parts.append(f"  - Changed: {', '.join(changed)}")
        decisions = e.get("key_decisions", [])
        if decisions:
            parts.append("  - Decisions:")
            for d in decisions:
                parts.append(f"    - {d}")
        parts.append("")

    return "\n".join(parts)


CST8 = timezone(timedelta(hours=8))
