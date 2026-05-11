"""Stack rule loader — discovers and loads extensible rules from rules/ directory.

Rules are Markdown files with YAML frontmatter declaring:
  - match conditions (files that must exist, or always:true)
  - prompt_rules (injected into PRD story descriptions)
  - quality_gates (validated against acceptanceCriteria in preflight)

New stacks can be supported by dropping a new .md into rules/ — no code changes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _ensure_yaml() -> Any:
    """Lazy-import yaml to avoid startup cost."""
    import yaml

    return yaml


def _extract_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Extract YAML frontmatter from a Markdown file.

    Returns (data dict, body text). If no frontmatter, returns ({}, text).
    """
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    yaml = _ensure_yaml()
    try:
        data = yaml.safe_load(parts[1].strip()) or {}
    except Exception:
        return {}, text
    body = parts[2].strip()
    return (data if isinstance(data, dict) else {}), body


def load_rules(rules_dir: Path) -> list[dict[str, Any]]:
    """Load all .md rule files (YAML frontmatter) from rules_dir."""
    rules: list[dict[str, Any]] = []
    if not rules_dir.is_dir():
        return rules
    for f in sorted(rules_dir.glob("*.md")):
        try:
            text = f.read_text(encoding="utf-8")
            data, _body = _extract_frontmatter(text)
            if data and isinstance(data, dict):
                data["_source"] = f.name
                rules.append(data)
        except Exception:
            continue
    return rules


def _matches(match_spec: dict[str, Any], project_dir: Path) -> bool:
    """Check if a single rule's match spec is satisfied by project_dir."""
    if match_spec.get("always"):
        return True
    for rel_path in match_spec.get("files", []):
        if (project_dir / rel_path).exists():
            return True
    # Keyword match against package.json (or any file content)
    for keyword_file in match_spec.get("keyword_files", []):
        target = project_dir / keyword_file
        if target.is_file():
            try:
                text = target.read_text(encoding="utf-8", errors="ignore")
                for kw in match_spec.get("keywords", []):
                    if kw in text:
                        return True
            except Exception:
                continue
    return False


def detect_matching_rules(project_dir: Path, rules_dir: Path) -> list[dict[str, Any]]:
    """Return rules whose match conditions are satisfied by project_dir."""
    matched: list[dict[str, Any]] = []
    for rule in load_rules(rules_dir):
        if _matches(rule.get("match", {}), project_dir):
            matched.append(rule)
    return matched


def _get_wiki_rules_summary(project_dir: Path, rules_dir: Path) -> str | None:
    """Check if a wiki-based rules summary exists and is fresh.

    Returns the summary text if wiki page is newer than the newest rules file,
    otherwise None (fall back to reading raw rules).
    """
    # Look for wiki summary in project's wiki/ or harness package wiki/
    wiki_candidates = [
        project_dir / "wiki" / "pages" / "harness-stack-rules.md",
        project_dir / ".." / "wiki" / "pages" / "harness-stack-rules.md",
        project_dir / ".." / ".." / "wiki" / "pages" / "harness-stack-rules.md",
    ]
    wiki_path: Path | None = None
    for candidate in wiki_candidates:
        if candidate.exists():
            wiki_path = candidate
            break
    if wiki_path is None:
        return None

    # Check freshness: wiki must be newer than newest rules file
    wiki_mtime = wiki_path.stat().st_mtime
    newest_rule_mtime = 0.0
    if rules_dir.is_dir():
        for f in rules_dir.glob("*.md"):
            mtime = f.stat().st_mtime
            if mtime > newest_rule_mtime:
                newest_rule_mtime = mtime
    if newest_rule_mtime > wiki_mtime:
        return None  # Rules changed since wiki was written

    # Read wiki page body (skip frontmatter)
    text = wiki_path.read_text(encoding="utf-8")
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            text = parts[2].strip()
    return text


def get_prompt_rules(project_dir: Path, rules_dir: Path) -> str:
    """Assemble prompt injection text from all matched rules.

    Returns a single markdown-ready string (empty if no rules matched).

    Optimization: if a wiki-based rules summary exists and is fresh,
    read from wiki instead of parsing all raw rule files (saves ~3k tokens).
    """
    # Try wiki summary first
    wiki_summary = _get_wiki_rules_summary(project_dir, rules_dir)
    if wiki_summary is not None:
        return wiki_summary

    matched = detect_matching_rules(project_dir, rules_dir)
    lines: list[str] = []
    for rule in matched:
        pr = rule.get("prompt_rules", [])
        if isinstance(pr, list):
            lines.extend(str(item) for item in pr if item)
        elif isinstance(pr, str) and pr.strip():
            lines.append(pr.strip())
    if not lines:
        return ""
    # Deduplicate while preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for line in lines:
        if line not in seen:
            seen.add(line)
            deduped.append(line)
    return "\n".join(deduped)


def get_quality_gates(project_dir: Path, rules_dir: Path) -> list[dict[str, Any]]:
    """Return flattened quality gate definitions for matched rules."""
    matched = detect_matching_rules(project_dir, rules_dir)
    gates: list[dict[str, Any]] = []
    for rule in matched:
        for gate in rule.get("quality_gates", []):
            gate_copy = dict(gate)
            gate_copy["_rule_source"] = rule.get("_source", "unknown")
            gates.append(gate_copy)
    return gates


def validate_story_against_rules(
    story: dict[str, Any],
    project_dir: Path,
    rules_dir: Path,
) -> list[str]:
    """Validate a single story's acceptance criteria against matched quality gates.

    Returns a list of human-readable warnings (empty if all valid).
    """
    warnings: list[str] = []
    gates = get_quality_gates(project_dir, rules_dir)
    if not gates:
        return warnings

    criteria_raw = story.get("acceptanceCriteria", [])
    criteria = [str(c).lower() for c in criteria_raw]
    sid = story.get("id", "unknown")
    title = story.get("title", "").lower()
    desc = story.get("description", "").lower()

    for gate in gates:
        scope = gate.get("scope", "all")

        # --- Scope filtering ---
        if scope == "code":
            exclude = gate.get("exclude_story_prefixes", [])
            if any(str(sid).startswith(p) for p in exclude):
                continue
        elif scope == "ui":
            is_ui = (
                str(sid).startswith(("UI", "FE", "PAGE"))
                or "ui" in title
                or "page" in title
                or "component" in title
                or "frontend" in desc
            )
            if not is_ui:
                continue
        elif scope == "backend":
            is_be = (
                str(sid).startswith(("API", "BE", "SVC"))
                or "api" in title
                or "endpoint" in title
                or "service" in title
                or "backend" in desc
            )
            if not is_be:
                continue

        # --- Keyword check ---
        keywords = [str(k).lower() for k in gate.get("keywords", [])]
        if not any(kw in c for c in criteria for kw in keywords):
            msg = gate.get("message", f"{sid}: missing required criterion")
            warnings.append(msg)

    return warnings


def supplement_story_criteria(
    story: dict[str, Any],
    project_dir: Path,
    rules_dir: Path,
) -> list[str]:
    """Auto-supplement missing acceptance criteria based on matched quality gates.

    Mutates story['acceptanceCriteria'] in place.
    Returns list of human-readable descriptions of what was added.
    """
    added: list[str] = []
    gates = get_quality_gates(project_dir, rules_dir)
    if not gates:
        return added

    criteria_raw = story.get("acceptanceCriteria", [])
    criteria_lower = [str(c).lower() for c in criteria_raw]
    sid = story.get("id", "unknown")
    title = story.get("title", "").lower()
    desc = story.get("description", "").lower()

    for gate in gates:
        scope = gate.get("scope", "all")

        # --- Scope filtering ---
        if scope == "code":
            exclude = gate.get("exclude_story_prefixes", [])
            if any(str(sid).startswith(p) for p in exclude):
                continue
        elif scope == "ui":
            is_ui = (
                str(sid).startswith(("UI", "FE", "PAGE"))
                or "ui" in title
                or "page" in title
                or "component" in title
                or "frontend" in desc
            )
            if not is_ui:
                continue
        elif scope == "backend":
            is_be = (
                str(sid).startswith(("API", "BE", "SVC"))
                or "api" in title
                or "endpoint" in title
                or "service" in title
                or "backend" in desc
            )
            if not is_be:
                continue

        # --- Keyword check ---
        keywords = [str(k).lower() for k in gate.get("keywords", [])]
        if not any(kw in c for c in criteria_lower for kw in keywords):
            required = gate.get("required_criterion", "")
            if required and required.lower() not in criteria_lower:
                criteria_raw.append(required)
                criteria_lower.append(required.lower())
                added.append(f"{sid}: added '{required}'")

    if added:
        story["acceptanceCriteria"] = criteria_raw

    return added


# ---------------------------------------------------------------------------
# CLI entry point (used by bash scripts)
# ---------------------------------------------------------------------------


def _cli() -> None:
    import sys

    args = sys.argv[1:]
    if len(args) < 2:
        print("Usage: python rule_loader.py <command> <project_dir> [rules_dir]", file=sys.stderr)
        sys.exit(1)

    command = args[0]
    project_dir = Path(args[1]).resolve()
    rules_dir = Path(args[2]).resolve() if len(args) > 2 else (Path(__file__).parent.parent.parent / ".claude" / "rules")

    if command == "get-prompt-rules":
        print(get_prompt_rules(project_dir, rules_dir))
    elif command == "get-matched-rules":
        import json

        matched = detect_matching_rules(project_dir, rules_dir)
        print(json.dumps([{"id": r.get("id"), "name": r.get("name")} for r in matched]))
    else:
        print(f"Unknown command: {command}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    _cli()
