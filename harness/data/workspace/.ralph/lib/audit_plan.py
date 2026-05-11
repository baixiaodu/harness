"""Convert Chrome DevTools audit results into a repair prd.json.

Reads audit-results.json, categorizes issues by severity and page,
and writes a self-contained audit-fix-prd.json for Ralph to execute.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def load_audit_results(path: Path) -> dict | None:
    """Load audit-results.json if it exists and is valid."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return None


def categorize_issues(audit: dict) -> dict[str, list[dict]]:
    """Group issues by category (performance, accessibility, seo, bestPractices, other)."""
    categories: dict[str, list[dict]] = {
        "performance": [],
        "accessibility": [],
        "seo": [],
        "bestPractices": [],
        "other": [],
    }
    for route in audit.get("routes", []):
        route_path = route.get("path", "/")
        for issue in route.get("issues", []):
            cat = issue.get("category", "other").lower()
            entry = {**issue, "route": route_path}
            if cat in categories:
                categories[cat].append(entry)
            else:
                categories["other"].append(entry)
    return categories


def generate_stories(categories: dict[str, list[dict]]) -> list[dict]:
    """Generate user stories from categorized issues."""
    stories: list[dict] = []
    story_id = 1

    for cat, issues in categories.items():
        if not issues:
            continue
        errors = [i for i in issues if i.get("severity") == "error"]
        warnings = [i for i in issues if i.get("severity") == "warning"]

        if errors:
            routes = ", ".join(sorted(set(i["route"] for i in errors)))
            stories.append({
                "id": f"US-AUDIT-{story_id:03d}",
                "title": f"Fix {cat} errors",
                "description": f"Fix {len(errors)} {cat} error(s) found during Chrome DevTools audit on routes: {routes}",
                "acceptanceCriteria": [
                    f"Fix {cat} error: {e['title']} on {e['route']}" for e in errors[:5]
                ] + ([f"... and {len(errors) - 5} more {cat} errors"] if len(errors) > 5 else []),
                "priority": story_id,
                "passes": False,
            })
            story_id += 1

        if warnings:
            routes = ", ".join(sorted(set(i["route"] for i in warnings)))
            stories.append({
                "id": f"US-AUDIT-{story_id:03d}",
                "title": f"Fix {cat} warnings",
                "description": f"Fix {len(warnings)} {cat} warning(s) found during Chrome DevTools audit on routes: {routes}",
                "acceptanceCriteria": [
                    f"Fix {cat} warning: {w['title']} on {w['route']}" for w in warnings[:5]
                ] + ([f"... and {len(warnings) - 5} more {cat} warnings"] if len(warnings) > 5 else []),
                "priority": story_id,
                "passes": False,
            })
            story_id += 1

    return stories


def build_prd_json(audit: dict, stories: list[dict]) -> dict:
    """Build a complete prd.json dict for the audit-fix phase."""
    summary = audit.get("summary", {})
    return {
        "projectName": audit.get("project", "audit-fix"),
        "branchName": audit.get("branchName", "agent/untitled"),
        "title": f"Audit Fix — {summary.get('totalIssues', 0)} issue(s) from Chrome DevTools",
        "description": (
            "Repair phase generated from Chrome DevTools audit results. "
            "Fix all issues before marking stories as complete."
        ),
        "userStories": stories,
        "phase": audit.get("phase", 1),
        "totalPhases": 1,
    }


def write_prd_json(prd_path: Path, prd: dict) -> None:
    """Atomic write of prd.json."""
    prd_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = prd_path.with_suffix(prd_path.suffix + ".tmp")
    tmp.write_text(json.dumps(prd, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.rename(prd_path)


def main() -> int:
    """CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage: python audit_plan.py <audit-results.json> [--output-prd <prd.json>]")
        return 1

    audit_path = Path(sys.argv[1])
    output_prd: Path | None = None

    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "--output-prd" and i + 1 < len(sys.argv):
            output_prd = Path(sys.argv[i + 1])
            i += 2
        else:
            i += 1

    audit = load_audit_results(audit_path)
    if audit is None:
        print("No audit results found or invalid JSON.")
        return 0

    summary = audit.get("summary", {})
    if summary.get("totalIssues", 0) == 0:
        print("No issues found in audit.")
        return 0

    categories = categorize_issues(audit)
    stories = generate_stories(categories)
    if not stories:
        print("No actionable stories generated from audit.")
        return 0

    prd = build_prd_json(audit, stories)

    if output_prd is None:
        runtime_dir = audit_path.parent
        output_prd = runtime_dir / "phases" / "audit-fix-prd.json"

    write_prd_json(output_prd, prd)
    print(f"Wrote audit-fix prd.json: {output_prd} ({len(stories)} stories)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
