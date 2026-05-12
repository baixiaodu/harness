"""harness context — monitor and report context system health.

Scans today.md, projects.md, wiki/, and Ralph state to produce a composite
health score with actionable warnings.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from harness.colors import bold, dim, error, info, ok, warn, print_panel
from harness.context_monitor import scan_all, write_alert_to_today
from harness.discovery import find_workspace


def register_context(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    parser = subparsers.add_parser(
        "context",
        help="Monitor context/memory system health",
    )
    parser.add_argument(
        "--json", action="store_true", help="Output as JSON"
    )
    parser.add_argument(
        "--jsonl", action="store_true", help="Output as single-line JSONL"
    )
    parser.add_argument(
        "--today", action="store_true", help="Only today.md metrics"
    )
    parser.add_argument(
        "--projects", action="store_true", help="Only projects.md metrics"
    )
    parser.add_argument(
        "--wiki", action="store_true", help="Only wiki metrics"
    )
    parser.add_argument(
        "--ralph", action="store_true", help="Only Ralph metrics"
    )
    parser.add_argument(
        "--alert",
        action="store_true",
        help="Write alert to today.md if degraded/critical",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Poll every 30s and refresh (TUI-like)",
    )
    parser.set_defaults(func=handle_context)


def _status_emoji(status: str) -> str:
    return {"healthy": "✓", "degraded": "⚠", "critical": "✗"}.get(status, "?")


def _status_color(status: str) -> str:
    return {"healthy": ok, "degraded": warn, "critical": error}.get(
        status, dim
    )


def _human_report(data: dict) -> str:
    """Build human-readable report string."""
    lines: list[str] = []

    score = data.get("score", 0)
    status = data.get("status", "unknown")
    warnings = data.get("warnings", [])

    # Header
    color_fn = _status_color(status)
    lines.append(
        f"Score: {bold(str(score))}/100  {color_fn(f'[{status}]')}"
    )
    lines.append(
        f"Scanned: {data.get('scanned_at', 'N/A')[:19].replace('T', ' ')}"
    )
    if warnings:
        lines.append("")
        lines.append(bold("Warnings:"))
        for w in warnings:
            lines.append(f"  {warn('•')} {w}")

    # today.md
    today = data.get("today", {})
    if today:
        lines.append("")
        lines.append(bold("Today.md"))
        size = today.get("file_size_bytes", 0)
        size_str = f"{size / 1024:.1f}KB" if size > 1024 else f"{size}B"
        lines.append(
            f"  Entries: {today.get('entry_count', 0)} "
            f"(WK={today.get('wk_count', 0)} SN={today.get('sn_count', 0)}) "
            f"[{size_str}]"
        )
        lines.append(
            f"  Last: {today.get('last_entry_date', 'N/A')} "
            f"({today.get('days_stale', 0)}d stale)"
        )
        if today.get("projects_mentioned"):
            lines.append(
                f"  Projects: {', '.join(today['projects_mentioned'][:5])}"
            )
        exp_total = today.get("experience_recorded_total", 0)
        exp_count = today.get("experience_recorded_count", 0)
        if exp_total:
            pct = exp_count / exp_total * 100
            lines.append(f"  Experience recorded: {exp_count}/{exp_total} ({pct:.0f}%)")

    # projects.md
    projects = data.get("projects", {})
    if projects:
        lines.append("")
        lines.append(bold("Projects.md"))
        lines.append(f"  Active: {projects.get('active_project_count', 0)}")
        stale = projects.get("stale_projects", [])
        if stale:
            names = ", ".join(
                f"{p['name']}({p['days_since_update']}d)" for p in stale[:3]
            )
            lines.append(f"  Stale: {warn(names)}")
        wiki_rows = projects.get("wiki_health_rows", [])
        if wiki_rows:
            lines.append(f"  Wiki health: {len(wiki_rows)} workspace(s)")
        elif projects.get("missing_memory_routes"):
            lines.append(f"  Wiki health: {dim('section missing')}")

    # wiki
    wiki = data.get("wiki", {})
    if wiki:
        lines.append("")
        lines.append(bold("Wiki"))
        if not wiki.get("has_wiki", False):
            lines.append("  Status: no wiki directory")
        else:
            lines.append(f"  Pages: {wiki.get('page_count', 0)}  Sources: {wiki.get('source_count', 0)}")
            lines.append(f"  Index: {'yes' if wiki.get('index_exists') else 'no'}")
            issues = []
            if wiki.get("orphan_count", 0):
                issues.append(f"orphans={wiki['orphan_count']}")
            if wiki.get("phantom_count", 0):
                issues.append(f"phantoms={wiki['phantom_count']}")
            if wiki.get("broken_ref_count", 0):
                issues.append(f"broken-refs={wiki['broken_ref_count']}")
            if issues:
                lines.append(f"  Issues: {warn(', '.join(issues))}")
            last = wiki.get("last_ingest_date")
            if last:
                lines.append(f"  Last ingest: {last}")

    # Ralph
    ralph = data.get("ralph", {})
    if ralph:
        lines.append("")
        lines.append(bold("Ralph (7d)"))
        lines.append(
            f"  Completed: {ralph.get('completed_sessions_7d', 0)}  "
            f"Crashed: {ralph.get('crashed_sessions_7d', 0)}  "
            f"Active: {ralph.get('active_session_count', 0)}"
        )
        rate = ralph.get("avg_story_completion_rate", 0)
        if rate:
            lines.append(f"  Story completion: {rate:.0f}%")
        failures = ralph.get("failure_types", {})
        if failures:
            f_str = ", ".join(f"{k}={v}" for k, v in list(failures.items())[:3])
            lines.append(f"  Failures: {f_str}")

    return "\n".join(lines)


def handle_context(args: argparse.Namespace) -> int:
    workspace = find_workspace(Path.cwd())
    workspace_root = Path(workspace) if workspace else None

    if args.watch:
        return _watch_mode(workspace_root)

    data = scan_all(workspace_root)

    # Filter to specific section if requested
    if args.today:
        data = {"scanned_at": data["scanned_at"], **data.get("today", {})}
    elif args.projects:
        data = {"scanned_at": data["scanned_at"], **data.get("projects", {})}
    elif args.wiki:
        data = {"scanned_at": data["scanned_at"], **data.get("wiki", {})}
    elif args.ralph:
        data = {"scanned_at": data["scanned_at"], **data.get("ralph", {})}

    if args.jsonl:
        print(json.dumps(data, ensure_ascii=False, default=str))
    elif args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    else:
        report = _human_report(data)
        if not args.today and not args.projects and not args.wiki and not args.ralph:
            print_panel(report, title="Context Health", style="cyan")
        else:
            print(report)

    # Alert if requested and degraded/critical
    if args.alert and not (args.today or args.projects or args.wiki or args.ralph):
        write_alert_to_today({
            "score": data["score"],
            "status": data["status"],
            "warnings": data.get("warnings", []),
        }, workspace_root)

    return 0


def _watch_mode(workspace_root: Path | None) -> int:
    """Poll every 30s and redraw."""
    try:
        while True:
            data = scan_all(workspace_root)
            report = _human_report(data)
            os.system("clear" if os.name != "nt" else "cls")
            print_panel(report, title="Context Health (watch mode)", style="cyan")
            print(dim("Refreshing every 30s — Ctrl+C to exit"))
            time.sleep(30)
    except KeyboardInterrupt:
        print("\nExited watch mode.")
        return 0
