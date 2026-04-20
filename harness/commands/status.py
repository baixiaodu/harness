"""harness status — show session state and progress."""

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
    parser = subparsers.add_parser("status", help="Show session state and progress")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.set_defaults(func=handle_status)


def handle_status(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    state_path = templates / "session-state.json"
    if not state_path.exists():
        print(error("No session-state.json found."), file=sys.stderr)
        return 1

    try:
        text = state_path.read_text(encoding="utf-8")
        data = json.loads(text)
    except Exception as e:
        print(error(f"Failed to read session state: {e}"), file=sys.stderr)
        return 1

    session = data.get("session", {})
    current_story = data.get("currentStory", {})
    phase = data.get("phase", {})
    current_agent = data.get("currentAgent", "coding")

    status = session.get("status", "unknown")
    status_color = ok if status in ("complete", "running") else warn if status in ("recovering", "needs_review") else error

    lines = [
        f"Project:     {project.name}",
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
    lines.extend([
        "",
        bold("Queue:"),
        f"  Pending:   {len(pending)}",
        f"  Completed: {len(completed)}",
    ])

    print_panel("\n".join(lines), title="Harness Status", style="cyan")
    return 0
