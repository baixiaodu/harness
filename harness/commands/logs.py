"""harness logs — structured log viewer.

Supports tailing progress.txt (legacy) and querying structured JSONL logs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from harness.colors import dim, error, info, ok, warn
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir
from harness.logger import format_record, iter_log_records


def register_logs(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("logs", help="View structured logs or tail progress.txt")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("-n", type=int, default=50, dest="lines", help="Number of lines (default: 50)")
    parser.add_argument("--follow", action="store_true", help="Follow like tail -f (progress.txt only)")
    parser.add_argument("--level", help="Filter by log level (DEBUG/INFO/WARN/ERROR/CRITICAL)")
    parser.add_argument("--scope", help="Filter by scope (cli/ralph/executor/audit/overseer/system)")
    parser.add_argument("--event", help="Filter by event type")
    parser.add_argument("--session", help="Filter by session ID")
    parser.add_argument("--since", help="Start time (ISO-8601)")
    parser.add_argument("--until", help="End time (ISO-8601)")
    parser.add_argument("--json", action="store_true", help="Output raw JSON lines")
    parser.add_argument("--structured", action="store_true", help="Query structured logs (default if --level/scope/event/session specified)")
    parser.set_defaults(func=handle_logs)


def _tail_progress(progress: Path, lines: int, follow: bool) -> int:
    """Tail progress.txt (legacy behavior)."""
    if follow:
        import subprocess
        proc = subprocess.run(["tail", "-f", str(progress)])
        return proc.returncode

    try:
        text = progress.read_text(encoding="utf-8").splitlines()
        tail = text[-lines:] if len(text) > lines else text
        for line in tail:
            print(line)
        if len(text) > lines:
            print(dim(f"... {len(text) - lines} earlier lines omitted"))
    except Exception as e:
        print(error(f"Failed to read progress: {e}"), file=sys.stderr)
        return 1
    return 0


def _query_structured_logs(
    log_dir: Path,
    *,
    level: str | None = None,
    scope: str | None = None,
    event: str | None = None,
    session: str | None = None,
    since: str | None = None,
    until: str | None = None,
    lines: int = 50,
    json_mode: bool = False,
) -> int:
    """Query structured JSONL logs with filters."""
    if not log_dir.exists():
        print(error(f"Log directory not found: {log_dir}"), file=sys.stderr)
        print(info("Run a harness command first to generate logs."), file=sys.stderr)
        return 1

    records = list(iter_log_records(
        log_dir,
        level=level,
        scope=scope,
        event=event,
        session_id=session,
        since=since,
        until=until,
        limit=lines,
    ))

    if not records:
        print("No log entries match the given filters.")
        return 0

    # Reverse so newest is last (natural reading order)
    records.reverse()

    for record in records:
        if json_mode:
            print(json.dumps(record, ensure_ascii=False, default=str))
        else:
            print(format_record(record))

    return 0


def handle_logs(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    # Determine whether to use structured logs or legacy progress.txt
    use_structured = (
        args.structured
        or args.level
        or args.scope
        or args.event
        or args.session
        or args.since
        or args.until
        or args.json
    )

    if use_structured:
        runtime_dir = templates / "projects" / project.name
        if not runtime_dir.is_dir():
            runtime_dir = templates
        log_dir = runtime_dir / "logs"
        return _query_structured_logs(
            log_dir,
            level=args.level,
            scope=args.scope,
            event=args.event,
            session=args.session,
            since=args.since,
            until=args.until,
            lines=args.lines,
            json_mode=args.json,
        )

    # Legacy: tail progress.txt
    progress = templates / "progress.txt"
    if not progress.exists():
        print(error("No progress.txt found."), file=sys.stderr)
        return 1

    return _tail_progress(progress, args.lines, args.follow)
