"""harness status — show session state, progress, and aggregated metrics."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from harness.colors import bold, dim, error, info, ok, warn, print_panel
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir


def register_status(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("status", help="Show session state, progress, and metrics")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("--metrics", action="store_true", help="Show aggregated session metrics")
    parser.set_defaults(func=handle_status)


def _find_state_path(project: Path) -> Path | None:
    """Resolve session-state.json from workspace/.ralph/projects/<name>/."""
    templates = find_templates_dir()
    if templates:
        # Runtime state lives in workspace/.ralph/projects/<name>/
        candidate = templates / "projects" / project.name / "session-state.json"
        if candidate.is_file():
            return candidate
        # Fallback: workspace-level (single-project layout)
        candidate = templates / "session-state.json"
        if candidate.is_file():
            return candidate
    return None


def _find_runtime_dir(project: Path) -> Path | None:
    """Resolve runtime dir (workspace/.ralph/projects/<name>/)."""
    templates = find_templates_dir()
    if templates:
        candidate = templates / "projects" / project.name
        if candidate.is_dir():
            return candidate
        return templates
    return None


def handle_status(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)

    state_path = _find_state_path(project)
    if state_path is None:
        print(error("No session-state.json found (try running a session first)."), file=sys.stderr)
        return 1

    try:
        text = state_path.read_text(encoding="utf-8")
        data = json.loads(text)
    except Exception as e:
        print(error(f"Failed to read session state: {e}"), file=sys.stderr)
        return 1

    if args.metrics:
        runtime_dir = _find_runtime_dir(project)
        return _show_metrics(data, runtime_dir or state_path.parent)
    else:
        return _show_status(data, project.name)


def _show_status(data: dict, project_name: str) -> int:
    session = data.get("session", {})
    current_story = data.get("currentStory") or {}
    phase = data.get("phase", {})
    current_agent = data.get("currentAgent", "coding")

    status = session.get("status", "unknown")
    status_color = (
        ok if status in ("complete", "running") else
        warn if status in ("recovering", "needs_review") else
        error
    )

    lines = [
        f"Project:     {project_name}",
        f"Status:      {status_color(status)}",
        f"Session:     {session.get('id', 'N/A')}",
        f"Tool:        {session.get('tool', 'N/A')}",
        f"Iterations:  {session.get('currentIteration', 0)} / {session.get('maxIterations', 0)}",
        f"Agent:       {current_agent}",
    ]

    if current_story:
        lines.extend([
            "",
            bold("Current Story:"),
            f"  ID:     {current_story.get('id', 'N/A')}",
            f"  Title:  {current_story.get('title', 'N/A')}",
            f"  Attempt: {current_story.get('attemptNumber', 0)}",
        ])

    if phase:
        lines.extend([
            "",
            bold("Phase:"),
            f"  Current: {phase.get('current', 0)} / {phase.get('total', 0)}",
            f"  Title:   {phase.get('title', 'N/A')}",
        ])

    pending = data.get("pendingStories", [])
    completed = data.get("completedStories", [])
    skipped = data.get("skippedStories", [])
    failures = data.get("failureHistory", [])
    lines.extend([
        "",
        bold("Queue:"),
        f"  Pending:   {len(pending)}",
        f"  Completed: {len(completed)}",
        f"  Skipped:   {len(skipped)}",
        f"  Failures:  {len(failures)}",
    ])

    print_panel("\n".join(lines), title="Harness Status", style="cyan")
    return 0


def _load_context_history(runtime_dir: Path) -> list[dict]:
    """Load per-iteration context history."""
    history_path = runtime_dir / "context-history.jsonl"
    if not history_path.exists():
        return []

    entries: list[dict] = []
    for line in history_path.read_text(encoding="utf-8").strip().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def _show_metrics(data: dict, runtime_dir: Path) -> int:
    """Compute and display aggregated metrics."""
    session = data.get("session", {})
    completed = data.get("completedStories", [])
    failures = data.get("failureHistory", [])
    pending = data.get("pendingStories", [])
    skipped = data.get("skippedStories", [])
    phase = data.get("phase", {})

    total_iter = session.get("currentIteration", 0)
    max_iter = session.get("maxIterations", 0)

    # Per-iteration history
    history = _load_context_history(runtime_dir)

    # --- Iteration stats ---
    durations = [h.get("duration_seconds", 0) for h in history if isinstance(h.get("duration_seconds"), (int, float))]
    avg_duration = sum(durations) / len(durations) if durations else 0
    total_duration = sum(durations)

    iter_lines = [
        f"  Total:       {total_iter} / {max_iter}",
        f"  Utilization: {_pct(total_iter, max_iter)}",
    ]
    if durations:
        iter_lines.append(f"  Avg duration: {_fmt_duration(avg_duration)}")
        iter_lines.append(f"  Total time:   {_fmt_duration(total_duration)}")

    # --- Failure stats ---
    failure_rate = len(failures) / total_iter * 100 if total_iter > 0 else 0
    by_type: dict[str, int] = {}
    for f in failures:
        ft = f.get("failureType", f.get("failure_type", "unknown"))
        by_type[ft] = by_type.get(ft, 0) + 1

    fail_lines = [f"  Total:  {len(failures)}  ({failure_rate:.0f}% of iterations)"]
    if by_type:
        fail_lines.append("  By type:")
        for ft, count in sorted(by_type.items(), key=lambda x: -x[1]):
            fail_lines.append(f"    {ft}: {count}")

    # --- Story stats ---
    total_stories = len(completed) + len(pending) + len(skipped)
    completion_rate = len(completed) / total_stories * 100 if total_stories > 0 else 0
    story_durations = [
        s.get("durationSeconds", s.get("duration_seconds", 0))
        for s in completed
        if isinstance(s.get("durationSeconds", s.get("duration_seconds", 0)), (int, float))
    ]
    avg_story_dur = sum(story_durations) / len(story_durations) if story_durations else 0

    story_lines = [
        f"  Total:     {total_stories}",
        f"  Completed: {ok(str(len(completed)))}",
        f"  Pending:   {warn(str(len(pending))) if len(pending) > 0 else str(len(pending))}",
        f"  Skipped:   {warn(str(len(skipped))) if len(skipped) > 0 else str(len(skipped))}",
        f"  Rate:      {completion_rate:.0f}%",
    ]
    if avg_story_dur > 0:
        story_lines.append(f"  Avg time:  {_fmt_duration(avg_story_dur)}")

    # --- Git stats ---
    total_files = sum(h.get("git_diff", {}).get("files", 0) for h in history)
    total_ins = sum(h.get("git_diff", {}).get("insertions", 0) for h in history)
    total_del = sum(h.get("git_diff", {}).get("deletions", 0) for h in history)

    git_lines = []
    if total_files > 0:
        git_lines.append(f"  Files changed: {total_files}")
        git_lines.append(f"  Lines: +{total_ins}/-{total_del}")
    else:
        git_lines.append(dim("  (no git data recorded)"))

    # --- Trend (last 10) ---
    recent = history[-10:] if len(history) > 10 else history
    recent_fails = sum(1 for h in recent if h.get("exit_code", 0) != 0)
    recent_durs = [
        h.get("duration_seconds", 0) for h in recent
        if isinstance(h.get("duration_seconds"), (int, float))
    ]
    avg_recent_dur = sum(recent_durs) / len(recent_durs) if recent_durs else 0

    trend_bar = _trend_sparkline(recent)
    trend_lines = [
        f"  Last {len(recent)} iters:",
    ]
    if trend_bar:
        trend_lines.append(f"  {' ':>16}{trend_bar}")
    trend_lines.append(f"  Failures:      {recent_fails}/{len(recent)}")
    if avg_recent_dur > 0:
        trend_lines.append(f"  Avg duration:  {_fmt_duration(avg_recent_dur)}")

    # --- Phase info ---
    phase_lines = []
    if phase and phase.get("current", 0) > 0:
        phase_lines.append(f"  Phase {phase['current']}/{phase['total']}: {phase.get('title', '')}")

    # --- Assemble output ---
    sections = [
        (bold("Iterations"), iter_lines),
        (bold("Failures"), fail_lines),
        (bold("Stories"), story_lines),
        (bold("Git"), git_lines),
        (bold("Trend"), trend_lines),
    ]
    if phase_lines:
        sections.insert(0, (bold("Phase"), phase_lines))

    panel_lines: list[str] = []
    for title, body in sections:
        panel_lines.append(title)
        panel_lines.extend(body)
        panel_lines.append("")

    print_panel("\n".join(panel_lines).rstrip(), title="Harness Metrics", style="cyan")
    return 0


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _pct(n: int, total: int) -> str:
    if total <= 0:
        return "N/A"
    return f"{n / total * 100:.0f}%"


def _fmt_duration(seconds: float) -> str:
    """Format duration as human-readable string."""
    if seconds < 60:
        return f"{seconds:.0f}s"
    elif seconds < 3600:
        return f"{seconds / 60:.0f}m {seconds % 60:.0f}s"
    else:
        hours = int(seconds / 3600)
        mins = int((seconds % 3600) / 60)
        return f"{hours}h {mins}m"


def _trend_sparkline(history: list[dict]) -> str:
    """Generate a unicode sparkline from recent exit codes.

    ▁ = success (exit 0), ▂ = failure, ▄ = timeout, █ = crash.
    """
    if not history:
        return ""
    chars: list[str] = []
    for h in history:
        ec = h.get("exit_code", 0)
        if ec == 0:
            chars.append("▁")
        elif ec == 124:
            chars.append("▄")
        else:
            chars.append("█")
    return "".join(chars)
