"""harness wiki — wiki knowledge base operations."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from harness.wiki.extract import ProjectScanner, generate_analysis_json, generate_analysis_markdown
from harness.wiki.index import parse_index, rebuild_index
from harness.wiki.lint import auto_fix, run_lint
from harness.wiki.log import append_log, last_operation_date
from harness.wiki.sync import detect_changes, get_current_commit, pull_relevant_pages


def register_wiki(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("wiki", help="Wiki knowledge base operations")
    wiki_sub = parser.add_subparsers(dest="wiki_command")

    # harness wiki lint [--fix] [--json]
    lint = wiki_sub.add_parser("lint", help="Run structural checks")
    lint.add_argument("--fix", action="store_true", help="Auto-fix fixable issues")
    lint.add_argument("--json", action="store_true", help="Output as JSON")

    # harness wiki sync push [--json] [--since REF]
    sync = wiki_sub.add_parser("sync", help="Sync operations")
    sync_sub = sync.add_subparsers(dest="sync_command")

    push = sync_sub.add_parser("push", help="Detect changes since last sync")
    push.add_argument("--json", action="store_true", help="Output as JSON")
    push.add_argument("--since", type=str, default=None, help="Git ref to compare against")

    pull = sync_sub.add_parser("pull", help="Find pages matching keywords")
    pull.add_argument("--keywords", nargs="+", required=True, help="Search keywords")
    pull.add_argument("--json", action="store_true", help="Output as JSON")
    pull.add_argument("--top", type=int, default=5, help="Max results (default: 5)")

    # harness wiki status [--json]
    status = wiki_sub.add_parser("status", help="Show wiki health overview")
    status.add_argument("--json", action="store_true", help="Output as JSON")

    # harness wiki init
    wiki_sub.add_parser("init", help="Initialize wiki directory structure")

    # harness wiki extract <project-path>
    extract = wiki_sub.add_parser("extract", help="Scan codebase and generate analysis source")
    extract.add_argument("project_path", help="Path to the project to analyze")
    extract.add_argument("--output", "-o", type=str, default=None,
                         help="Output file path (default: wiki/sources/<name>-analysis.md)")
    extract.add_argument("--depth", type=int, default=4, help="Directory scan depth (default: 4)")
    extract.add_argument("--json", action="store_true", help="Output as JSON instead of markdown")

    # harness wiki prd-source <prd-file> --project <name> [--phase <N>]
    prd_src = wiki_sub.add_parser("prd-source", help="Generate wiki source from PRD file")
    prd_src.add_argument("prd_file", help="Path to prd.json")
    prd_src.add_argument("--project", required=True, help="Project name")
    prd_src.add_argument("--phase", type=int, default=1, help="Phase number (default: 1)")
    prd_src.add_argument("--mode", choices=["single", "multi"], default="multi", help="Execution mode")
    prd_src.add_argument("--workspace", type=str, default=None,
                         help="Workspace root (default: auto-detect from prd path)")

    parser.set_defaults(func=handle_wiki)


def _wiki_dir(args: argparse.Namespace) -> Path:
    """Resolve wiki directory — prefer project-level, fallback to workspace/CWD."""
    wiki_dir = getattr(args, "wiki_dir", None)
    if wiki_dir:
        return Path(wiki_dir)

    # 1. Try PROJECT_DIR env var (set by Ralph)
    import os
    project_dir = os.environ.get("PROJECT_DIR")
    if project_dir and (Path(project_dir) / "wiki").is_dir():
        return Path(project_dir) / "wiki"

    # 2. Try to find project-level wiki relative to CWD
    cwd = Path.cwd()
    # If CWD is inside a project dir (has wiki/), use it
    if (cwd / "wiki").is_dir():
        return cwd / "wiki"
    # If CWD is workspace root, look for project context
    from harness.discovery import find_workspace
    try:
        ws = find_workspace()
        if ws:
            # Check if there's a single project with wiki
            projects_dir = ws / "projects"
            if projects_dir.is_dir():
                for p in projects_dir.iterdir():
                    if p.is_dir() and (p / "wiki").is_dir():
                        return p / "wiki"
    except Exception:
        pass

    # 3. Default: CWD/wiki (backward compat)
    return cwd / "wiki"


def handle_wiki(args: argparse.Namespace) -> int:
    cmd = getattr(args, "wiki_command", None)
    if cmd is None:
        print("Usage: harness wiki <lint|sync|status|init|extract>")
        return 1

    wiki_dir = _wiki_dir(args)

    handlers = {
        "lint": _handle_lint,
        "sync": _handle_sync,
        "status": _handle_status,
        "init": _handle_init,
        "extract": _handle_extract,
        "prd-source": _handle_prd_source,
    }

    handler = handlers.get(cmd)
    if handler is None:
        print(f"Unknown wiki command: {cmd}")
        return 1

    return handler(args, wiki_dir)


# ---------------------------------------------------------------------------
# lint
# ---------------------------------------------------------------------------

def _handle_lint(args: argparse.Namespace, wiki_dir: Path) -> int:
    issues = run_lint(wiki_dir)

    if args.fix:
        fixable = [i for i in issues if i.fixable]
        if fixable:
            fixes = auto_fix(wiki_dir, fixable)
            for fix in fixes:
                print(f"  Fixed: {fix}")
        else:
            print("  No auto-fixable issues found.")

    if args.json:
        data = [
            {
                "check": i.check,
                "name": i.name,
                "severity": i.severity,
                "detail": i.detail,
                "fixable": i.fixable,
                "affected": i.affected,
            }
            for i in issues
        ]
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        _print_lint_report(issues)

    has_errors = any(i.severity == "error" for i in issues)
    return 1 if has_errors else 0


def _print_lint_report(issues: list) -> None:
    symbols = {"error": "X", "warn": "!", "info": "i", "pass": "+"}
    for i in issues:
        sym = symbols.get(i.severity, "?")
        print(f"  [{sym}] Check {i.check}: {i.name} — {i.detail}")
        if i.affected and len(i.affected) <= 5:
            for a in i.affected:
                print(f"      - {a}")


# ---------------------------------------------------------------------------
# sync
# ---------------------------------------------------------------------------

def _handle_sync(args: argparse.Namespace, wiki_dir: Path) -> int:
    sync_cmd = getattr(args, "sync_command", None)
    if sync_cmd == "push":
        return _handle_sync_push(args, wiki_dir)
    elif sync_cmd == "pull":
        return _handle_sync_pull(args, wiki_dir)
    else:
        print("Usage: harness wiki sync <push|pull>")
        return 1


def _handle_sync_push(args: argparse.Namespace, wiki_dir: Path) -> int:
    changes = detect_changes(wiki_dir, since=args.since)
    commit = get_current_commit()

    if args.json:
        data = [
            {
                "path": c.path,
                "category": c.category,
                "status": c.status,
                "insertions": c.insertions,
                "deletions": c.deletions,
            }
            for c in changes
        ]
        output = {"_commit": commit, "changes": data}
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        if not changes:
            print("  No changes detected.")
        else:
            for c in changes:
                print(f"  [{c.category}] {c.status}: {c.path} (+{c.insertions}/-{c.deletions})")

    return 0


def _handle_sync_pull(args: argparse.Namespace, wiki_dir: Path) -> int:
    index_path = wiki_dir / "index.md"
    results = pull_relevant_pages(index_path, args.keywords, top_n=args.top)

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        if not results:
            print("  No matching pages found.")
        else:
            for r in results:
                tags = ", ".join(r["tags"]) if r["tags"] else "—"
                print(f"  [{r['score']}] {r['title']} ({r['filename']}) tags: {tags}")

    return 0


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

def _handle_status(args: argparse.Namespace, wiki_dir: Path) -> int:
    issues = run_lint(wiki_dir)
    entries, stats = parse_index(wiki_dir / "index.md")

    if args.json:
        status_data = {
            "wiki_dir": str(wiki_dir),
            "stats": stats,
            "issues_count": len([i for i in issues if i.severity != "pass"]),
            "issues": [
                {"check": i.check, "name": i.name, "severity": i.severity, "detail": i.detail}
                for i in issues if i.severity != "pass"
            ],
        }
        print(json.dumps(status_data, indent=2, ensure_ascii=False))
    else:
        print(f"  Wiki: {wiki_dir}")
        print(f"  Pages: {stats.get('total_pages', 0)} "
              f"(entity: {stats.get('entity_pages', 0)}, "
              f"concept: {stats.get('concept_pages', 0)}, "
              f"synthesis: {stats.get('synthesis_pages', 0)})")
        if stats.get("last_updated"):
            print(f"  Last updated: {stats['last_updated']}")

        non_pass = [i for i in issues if i.severity != "pass"]
        if non_pass:
            print(f"  Issues: {len(non_pass)}")
            for i in non_pass:
                print(f"    [{i.severity}] {i.name}: {i.detail}")
        else:
            print("  Health: all checks passed")

    return 0


# ---------------------------------------------------------------------------
# extract
# ---------------------------------------------------------------------------

def _handle_extract(args: argparse.Namespace, wiki_dir: Path) -> int:
    project_path = Path(args.project_path).resolve()
    if not project_path.is_dir():
        print(f"Error: {project_path} is not a directory", file=sys.stderr)
        return 1

    scanner = ProjectScanner(project_path, max_depth=args.depth)
    analysis = scanner.scan()

    if args.json:
        data = generate_analysis_json(analysis)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        md = generate_analysis_markdown(analysis)
        output_path = args.output
        if output_path is None:
            # Default: write to wiki/sources/<name>-analysis.md
            sources_dir = wiki_dir / "sources"
            sources_dir.mkdir(parents=True, exist_ok=True)
            output_path = sources_dir / f"{analysis.name}-analysis.md"
        else:
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)

        output_path.write_text(md, encoding="utf-8")
        print(f"  Analysis written to {output_path}")
        print(f"  Type: {analysis.project_type}")
        print(f"  Frameworks: {', '.join(analysis.frameworks) or 'none detected'}")
        print(f"  Dependencies: {len(analysis.dependencies)}")
        print(f"  API routes: {len(analysis.api_routes)}")
        print(f"  Data models: {len(analysis.data_models)}")
        print()
        print("Next step: run `/wiki-ingest {}` to generate wiki pages".format(output_path.name))

    return 0


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------

def _handle_init(args: argparse.Namespace, wiki_dir: Path) -> int:
    pages_dir = wiki_dir / "pages"
    sources_dir = wiki_dir / "sources"

    wiki_dir.mkdir(parents=True, exist_ok=True)
    pages_dir.mkdir(exist_ok=True)
    sources_dir.mkdir(exist_ok=True)

    index_path = wiki_dir / "index.md"
    log_path = wiki_dir / "log.md"

    if not index_path.exists():
        rebuild_index(pages_dir, index_path)
        print(f"  Created {index_path}")

    if not log_path.exists():
        append_log(log_path, "init", pages=[], sources=[], summary="Wiki initialized")
        print(f"  Created {log_path}")

    print(f"  Wiki initialized at {wiki_dir}")
    return 0


# ---------------------------------------------------------------------------
# prd-source — generate wiki source from PRD
# ---------------------------------------------------------------------------


def _handle_prd_source(args: argparse.Namespace, wiki_dir: Path) -> int:
    """Generate a structured wiki source file from a PRD JSON file.

    This is the bash-callable entry point used by ralph-phases.sh after
    each phase completes. The generated source file is placed in
    wiki/sources/ and can be processed later by /wiki-ingest.
    """
    prd_path = Path(args.prd_file).resolve()
    if not prd_path.is_file():
        print(f"Error: PRD file not found: {prd_path}", file=sys.stderr)
        return 1

    try:
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"Error: Failed to parse PRD: {e}", file=sys.stderr)
        return 1

    project_name = args.project
    phase_num = args.phase
    mode = args.mode

    # Resolve wiki dir — may be specified via --workspace or auto-detected
    if args.workspace:
        wiki_dir = Path(args.workspace) / "wiki"
    if not wiki_dir.is_dir():
        # Try to auto-detect workspace root from prd path
        # prd is at .ralph/projects/<name>/state/prd.json
        # workspace root is 5 levels up
        candidate = prd_path
        for _ in range(5):
            candidate = candidate.parent
        if (candidate / "wiki").is_dir():
            wiki_dir = candidate / "wiki"
        else:
            print(f"  [wiki] No wiki/ directory found — skipping PRD source generation")
            return 0

    sources_dir = wiki_dir / "sources"
    sources_dir.mkdir(parents=True, exist_ok=True)

    summary_file = sources_dir / f"{project_name}-phase-{phase_num}-prd-summary.md"

    # Skip if already exists and is non-empty (idempotent)
    if summary_file.exists() and summary_file.stat().st_size > 10:
        print(f"  [wiki] PRD source already exists: {summary_file.name} — skipping")
        return 0

    # Extract data from PRD
    overview = prd.get("overview", prd.get("description", prd.get("title", "")))
    stories = prd.get("userStories", [])

    # Build summary
    lines = [
        f"# PRD Summary: {project_name} Phase {phase_num}",
        "",
        f"> Source: .ralph/projects/{project_name}/state/prd.json",
        f"> Date: {date.today().isoformat()}",
        f"> Mode: {mode}-phase",
        "",
        "## Overview",
        "",
        overview if overview else f"Phase {phase_num} of {project_name} — see PRD for details.",
        "",
        "## User Stories",
        "",
        "| ID | Title | Priority |",
        "|----|-------|----------|",
    ]

    for story in stories:
        sid = story.get("id", "?")
        title = story.get("title", "")
        priority = story.get("priority", "P1")
        lines.append(f"| {sid} | {title} | {priority} |")

    lines.append("")

    # Extract key decisions from acceptance criteria
    decisions = []
    for story in stories:
        ac_list = story.get("acceptanceCriteria", [])
        for ac in ac_list:
            ac_lower = ac.lower() if isinstance(ac, str) else ""
            if "create" in ac_lower and ("model" in ac_lower or "schema" in ac_lower):
                decisions.append(f"Data model: {ac[:80]}")
            elif "implement" in ac_lower and ("endpoint" in ac_lower or "api" in ac_lower):
                decisions.append(f"API architecture: {ac[:80]}")
            elif "set up" in ac_lower or "configure" in ac_lower:
                decisions.append(f"Infrastructure: {ac[:80]}")

    if decisions:
        lines.append("## Key Decisions")
        lines.append("")
        for d in decisions[:10]:
            lines.append(f"- {d}")
        lines.append("")

    # Tech context from IDENTITY.md if available
    identity_path = None
    candidate = prd_path
    for _ in range(5):
        candidate = candidate.parent
    if (candidate / "IDENTITY.md").is_file():
        identity_path = candidate / "IDENTITY.md"

    tech_lines = []
    if identity_path:
        try:
            content = identity_path.read_text(encoding="utf-8")
            for line in content.splitlines():
                stripped = line.strip()
                if stripped.startswith("Tech Stack:") or stripped.startswith("Stack:"):
                    tech_lines.append(f"- Framework: {stripped.split(':', 1)[1].strip()}")
                elif stripped.startswith("Language:"):
                    tech_lines.append(f"- Language: {stripped.split(':', 1)[1].strip()}")
                elif stripped.startswith("Database:"):
                    tech_lines.append(f"- Database: {stripped.split(':', 1)[1].strip()}")
        except Exception:
            pass

    if tech_lines:
        lines.append("## Tech Context")
        lines.append("")
        lines.extend(tech_lines)
        lines.append("")

    # Write
    summary_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  [wiki] PRD source generated: {summary_file.name} ({len(stories)} stories)")
    return 0
