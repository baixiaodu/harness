"""Directory resolution — single source of truth for template/runtime separation.

Replaces the 12-line copy-paste block that currently exists in 7 of 8 bash scripts.
"""

from __future__ import annotations

import os
from pathlib import Path


def resolve_templates_dir(script_dir: Path) -> Path:
    """Walk up from script_dir to find the directory containing ralph-state.sh.

    At each level, also checks for a `.ralph/` subdirectory.
    Returns script_dir itself if ralph-state.sh is not found within 4 levels.
    """
    current = script_dir.resolve()
    for _depth in range(5):
        if (current / "ralph-state.sh").exists():
            return current
        # Check .ralph/ subdirectory at this level
        ralph_sub = current / ".ralph"
        if ralph_sub.is_dir() and (ralph_sub / "ralph-state.sh").exists():
            return ralph_sub
        parent = current.parent
        if parent == current:
            break
        current = parent
    return script_dir.resolve()


def resolve_runtime_dir(script_dir: Path) -> Path:
    """Find the runtime .ralph/ directory (where prd.json lives).

    If the script's directory contains prd.json and is not the template dir,
    use it as runtime. Otherwise use script_dir itself.
    """
    sd = script_dir.resolve()
    if (sd / "state" / "prd.json").exists() or (sd / "prd.json").exists():
        return sd
    return sd


def detect_project_dir(templates_dir: Path, runtime_dir: Path) -> Path | None:
    """Detect the project directory from templates and runtime locations.

    Strategy:
    1. Extract project name from runtime_dir path (workspace/.ralph/projects/<name>/)
    2. Check if runtime_dir itself looks like a project (.git/, package.json, backend/)
    3. Check if runtime_dir's parent looks like a project
    4. When templates == runtime (single-project layout), scan runtime_dir's children
    5. Otherwise scan runtime_dir's siblings for first directory with .git/ or package.json
    """
    # Strategy 1: Extract project name from runtime_dir path
    # runtime_dir = workspace/.ralph/projects/<name>/
    if runtime_dir.name and runtime_dir.parent.name == "projects":
        workspace = runtime_dir.parent.parent.parent  # workspace/.ralph/projects/<name> -> workspace/
        candidate = workspace / "projects" / runtime_dir.name
        if candidate.is_dir():
            return candidate

    # Strategy 2: Check runtime_dir itself
    if (runtime_dir / ".git").exists() or (runtime_dir / "package.json").exists() or (runtime_dir / "backend").exists() or (runtime_dir / "frontend").exists():
        return runtime_dir

    parent = runtime_dir.parent

    # Strategy 3: Check if parent is the project itself
    if (parent / ".git").exists() or (parent / "package.json").exists() or (parent / "backend").exists() or (parent / "frontend").exists():
        return parent

    # Strategy 4: When templates == runtime, scan children (single-project layout at workspace level)
    if templates_dir == runtime_dir and runtime_dir.exists():
        try:
            for candidate in sorted(runtime_dir.iterdir()):
                if candidate.is_dir():
                    if (candidate / ".git").exists() or (candidate / "package.json").exists():
                        return candidate
        except PermissionError:
            pass

    # Strategy 5: Scan siblings
    if parent.exists():
        try:
            for candidate in sorted(parent.iterdir()):
                if candidate.is_dir():
                    if (candidate / ".git").exists() or (candidate / "package.json").exists():
                        return candidate
        except PermissionError:
            pass

    return None


def detect_project_name(project_dir: Path) -> str:
    """Return the project name from its directory name."""
    return project_dir.name or "unknown"


def find_all_projects(workspace_root: Path) -> list[Path]:
    """Scan workspace/.ralph/projects/ for all projects with session-state.json."""
    projects = []
    ralph_projects = workspace_root / ".ralph" / "projects"
    if ralph_projects.exists():
        for candidate in sorted(ralph_projects.iterdir()):
            if candidate.is_dir() and ((candidate / "state" / "session-state.json").exists() or (candidate / "session-state.json").exists()):
                project_dir = workspace_root / "projects" / candidate.name
                if project_dir.is_dir():
                    projects.append(project_dir)
    # Also check workspace-level .ralph (single-project layout)
    if (workspace_root / ".ralph" / "state" / "session-state.json").exists() or (workspace_root / ".ralph" / "session-state.json").exists():
        projects.append(workspace_root)
    return projects


def detect_session_name(project_name: str) -> str:
    """Return the tmux session name for a project."""
    return f"ralph-{project_name}"


# ---------------------------------------------------------------------------
# Plan → PRD conversion (replaces fragile awk script in ralph-phases.sh)
# ---------------------------------------------------------------------------


def convert_plan_to_prd(
    plan_path: Path,
    phase_num: int,
    total_phases: int,
    project_name: str = "",
) -> dict:
    """Parse a phase plan markdown file and return a PRD dict.

    Supports two formats:
    1. **User Story format** (preferred): ``## US-XXX: Title`` headings with bullet ACs.
    2. **Legacy Tasks format** (fallback): ``## Tasks`` section with ``[AT-XXX]`` markers.

    Bullet items (``-* ``) under a story become acceptance criteria.
    Other non-empty lines become the story description.
    """
    text = plan_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    # Extract title from first # or ## heading
    title = f"Phase {phase_num}"
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip()
            break

    # Extract branch name from first line containing "branch"
    # Default: feat/phase{N}-{slug} instead of agent/{project}
    branch = f"feat/phase{phase_num}-{project_name or 'unknown'}"
    for line in lines:
        if "branch" in line.lower():
            # Extract after "branch:" or "branch "
            parts = line.lower().split("branch", 1)
            if len(parts) == 2:
                branch = parts[1].strip().lstrip(": ").split()[0]
            break

    stories = _parse_us_format(lines)
    if not stories:
        stories = _parse_legacy_tasks_format(lines)

    # Append US-FINAL if not already present (phase completion ritual)
    has_final = any(s.get("id", "").startswith("US-FINAL") for s in stories)
    if not has_final and stories:
        max_prio = max((s.get("priority", 0) for s in stories), default=0)
        stories.append({
            "id": f"US-FINAL-P{phase_num}",
            "title": "Archive run, create feature branch, verify CI, and run browser audit",
            "description": "Archive Ralph artifacts, create feature branch with MERGE_REQUEST.md, verify local CI passes, and run Chrome DevTools audit for web apps.",
            "acceptanceCriteria": [
                "Create archive directory and move prd.json + progress.txt",
                "Ensure main branch exists (create from current HEAD if absent)",
                "Verify feature branch was merged into main with --no-ff (ralph-phases.sh handles the merge automatically; agent only verifies git log shows the merge commit)",
                "Write MERGE_REQUEST.md with task reference",
                "Run local CI and verify exit code 0",
                "If $WORKSPACE_ROOT/wiki/ exists: run wiki-lint check and report any issues",
                "If project is a web app (has package.json with dev script): start dev server, run Chrome DevTools Lighthouse audit on every route/page, save results to $RALPH_RUNTIME_DIR/audit-results.json",
            ],
            "priority": max_prio + 1,
            "passes": False,
        })

    return {
        "title": title,
        "branchName": branch,
        "userStories": stories,
        "phase": phase_num,
        "totalPhases": total_phases,
    }


def _parse_us_format(lines: list[str]) -> list[dict]:
    """Parse ``## US-XXX`` story headings with bullet acceptance criteria.

    Supports optional YAML frontmatter between ``---`` markers before a story heading:
        ---
        complexity: L
        type: frontend
        depends_on: US-001, US-002
        ---
        ## US-003: Build login page
    """
    stories: list[dict] = []
    current_story: dict | None = None
    story_priority = 0
    i = 0
    fm: dict = {}

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Detect YAML frontmatter before a story heading
        if stripped == "---" and i + 1 < len(lines):
            fm, consumed = _parse_story_frontmatter(lines, i)
            if fm:
                i += consumed
                # Next non-empty line should be the story heading
                while i < len(lines) and not lines[i].strip():
                    i += 1
                if i < len(lines):
                    line = lines[i]
                    stripped = line.strip()
                else:
                    break
            else:
                i += 1
                continue

        # Story heading: # US-XXX, ## US-XXX, or ### US-XXX
        if stripped.startswith("## ") or stripped.startswith("# ") or stripped.startswith("### "):
            heading = stripped.lstrip("#").strip()
            is_story = (
                heading.startswith("US-")
                or heading.startswith("Story ")
                or heading.startswith("User Story")
            )
            if is_story:
                if current_story is not None:
                    _finalize_story(current_story)
                    stories.append(current_story)

                story_priority += 1
                story_id = _extract_story_id(heading)
                story_title = _extract_story_title(heading)
                current_story = {
                    "id": story_id,
                    "title": story_title,
                    "description": "",
                    "acceptanceCriteria": [],
                    "priority": story_priority,
                    "passes": False,
                }
                # Attach frontmatter metadata if parsed
                if fm:
                    current_story["complexity"] = fm.get("complexity", "M")
                    current_story["type"] = fm.get("type", "backend")
                    current_story["dependsOn"] = fm.get("depends_on", [])
                    fm = {}
                i += 1
                continue

        if current_story is None:
            i += 1
            continue

        # Acceptance criteria: bullet items
        if stripped.startswith("- ") or stripped.startswith("* "):
            ac = stripped.lstrip("-* ").strip()
            if ac.startswith("[ ]") or ac.startswith("[x]") or ac.startswith("[X]"):
                ac = ac[3:].strip()
            if ac:
                current_story["acceptanceCriteria"].append(ac)
            i += 1
            continue

        # Description: other non-heading, non-empty lines
        if stripped and not stripped.startswith("#"):
            current_story["description"] = (
                current_story["description"] + " " + stripped
            ).strip()

        i += 1

    if current_story is not None:
        _finalize_story(current_story)
        stories.append(current_story)

    return stories


def _parse_story_frontmatter(lines: list[str], start_idx: int) -> tuple[dict, int]:
    """Parse key: value pairs between ``---`` markers.

    Returns (metadata_dict, lines_consumed).
    Returns empty dict if no closing ``---`` found within 10 lines.
    """
    metadata: dict = {}
    i = start_idx + 1  # skip opening ---
    end = min(start_idx + 12, len(lines))

    while i < end:
        stripped = lines[i].strip()
        if stripped == "---":
            # Found closing marker
            return metadata, i - start_idx + 1
        if stripped and ":" in stripped and not stripped.startswith("#"):
            key, _, value = stripped.partition(":")
            key = key.strip()
            value = value.strip()
            if key == "depends_on":
                # Parse comma-separated list
                metadata[key] = [v.strip() for v in value.split(",") if v.strip()]
            else:
                metadata[key] = value
        i += 1

    # No closing marker found — not valid frontmatter
    return {}, 0


def _parse_legacy_tasks_format(lines: list[str]) -> list[dict]:
    """Parse legacy ``## Tasks`` section with ``[AT-XXX]`` markers as stories."""
    stories: list[dict] = []
    in_tasks_section = False
    story_priority = 0
    import re as _re

    for line in lines:
        stripped = line.strip()

        # Enter Tasks section
        if stripped.lower().startswith("## tasks"):
            in_tasks_section = True
            continue

        # Exit Tasks section on next heading
        if in_tasks_section and stripped.startswith("## "):
            in_tasks_section = False
            continue

        if not in_tasks_section:
            continue

        # Parse [AT-XXX] Task description
        match = _re.match(r"^[\-*]\s*\[(AT-\d+)\]\s*(.+)", stripped)
        if match:
            story_priority += 1
            story_id = match.group(1).replace("AT-", "US-")
            story_title = match.group(2).strip()
            stories.append({
                "id": story_id,
                "title": story_title,
                "description": "",
                "acceptanceCriteria": [story_title],
                "priority": story_priority,
                "passes": False,
            })

    return stories


def _extract_story_id(heading: str) -> str:
    """Extract US-XXX id from a story heading."""
    import re
    match = re.search(r"US-[0-9]+[A-Z]?", heading)
    if match:
        return match.group(0)
    match = re.search(r"Story\s+(\d+)", heading, re.IGNORECASE)
    if match:
        return f"US-{match.group(1).zfill(3)}"
    return "US-UNKNOWN"


def _extract_story_title(heading: str) -> str:
    """Extract title text after the ID from a story heading."""
    import re
    # Remove US-XXX prefix
    title = re.sub(r"^US-[0-9]+[A-Z]?\s*[:\-]?\s*", "", heading, flags=re.IGNORECASE)
    # Remove Story N prefix
    title = re.sub(r"^Story\s+\d+\s*[:\-]?\s*", "", title, flags=re.IGNORECASE)
    return title.strip()


def _finalize_story(story: dict) -> None:
    """Auto-populate empty descriptions from acceptance criteria."""
    desc = story.get("description", "")
    ac_list = story.get("acceptanceCriteria", [])
    if (not desc or desc.strip() == "") and ac_list:
        story["description"] = "Acceptance criteria:\n" + "\n".join(
            f"  - {ac}" for ac in ac_list
        )
