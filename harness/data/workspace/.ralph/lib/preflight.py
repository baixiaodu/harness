"""Pre-flight check orchestration — runs before Ralph's main loop.

Consolidates all startup validations that currently live in ralph.sh:104-279
into a single Python call that returns a structured pass/fail result.

Checks:
  1. Disk space >= 500MB
  2. Memory >= 100MB (fail) / 500MB (warn)
  3. prd.json exists and is valid JSON (unless manifest mode)
  4. Project directory detection
  5. node_modules presence (warn only, auto-install if RALPH_AUTO_INSTALL=1)
  6. .gitignore includes .ralph/ (auto-fix)
  7. PRD story order validation
  8. Auto-populate empty story descriptions from acceptance criteria
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

from lib.health import get_disk_free_mb, get_memory_free_mb
from lib.schemas import PreflightCheck, PreflightResult


DISK_MIN_MB = 500
MEM_FAIL_MB = 100
MEM_WARN_MB = 500


def run_preflight(
    runtime_dir: Path,
    templates_dir: Path,
    project_dir: str | None = None,
    manifest_file: str | None = None,
    ralph_auto_install: bool = False,
) -> PreflightResult:
    """Run all pre-flight checks and return structured result."""
    checks: list[PreflightCheck] = []
    resolved_project_dir = ""

    # 1. Disk space
    disk_mb = get_disk_free_mb(runtime_dir)
    if disk_mb < DISK_MIN_MB:
        checks.append(PreflightCheck(
            name="disk_space", status="fail",
            detail=f"Only {disk_mb}MB free, need at least {DISK_MIN_MB}MB",
            value=str(disk_mb),
        ))
    else:
        checks.append(PreflightCheck(
            name="disk_space", status="pass",
            detail=f"{disk_mb}MB free", value=str(disk_mb),
        ))

    # 2. Memory
    mem_mb = get_memory_free_mb()
    if mem_mb >= 0:
        if mem_mb < MEM_FAIL_MB:
            checks.append(PreflightCheck(
                name="memory", status="fail",
                detail=f"Only {mem_mb}MB free, need at least {MEM_FAIL_MB}MB",
                value=str(mem_mb),
            ))
        elif mem_mb < MEM_WARN_MB:
            checks.append(PreflightCheck(
                name="memory", status="warn",
                detail=f"Only {mem_mb}MB free (below {MEM_WARN_MB}MB threshold)",
                value=str(mem_mb),
            ))
        else:
            checks.append(PreflightCheck(
                name="memory", status="pass",
                detail=f"{mem_mb}MB free", value=str(mem_mb),
            ))
    else:
        checks.append(PreflightCheck(
            name="memory", status="warn",
            detail="Cannot determine memory status", value="-1",
        ))

    # 3. PRD / manifest validation
    prd_file = runtime_dir / "state" / "prd.json"
    if manifest_file and Path(manifest_file).exists():
        checks.append(PreflightCheck(
            name="prd", status="pass",
            detail=f"Multi-phase mode: {manifest_file}",
        ))
    elif prd_file.exists():
        try:
            data = json.loads(prd_file.read_text(encoding="utf-8"))
            stories = data.get("userStories", [])
            if not stories:
                checks.append(PreflightCheck(
                    name="prd", status="fail",
                    detail="prd.json has no userStories — generate a PRD first",
                ))
            else:
                pending = sum(1 for s in stories if not s.get("passes", False))
                checks.append(PreflightCheck(
                    name="prd", status="pass",
                    detail=f"Valid JSON, {len(stories)} stories, {pending} pending",
                ))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            checks.append(PreflightCheck(
                name="prd", status="fail",
                detail=f"prd.json is not valid JSON: {e}",
            ))
    else:
        checks.append(PreflightCheck(
            name="prd", status="fail",
            detail=f"prd.json not found in {runtime_dir}",
        ))

    # 4. Project directory detection
    detected_dir = detect_project_dir(runtime_dir, templates_dir, project_dir)
    if detected_dir:
        resolved_project_dir = str(detected_dir)
        checks.append(PreflightCheck(
            name="project_dir", status="pass",
            detail=f"Project directory: {detected_dir}",
        ))
        # 5. node_modules check
        nm_check = check_node_modules(detected_dir, ralph_auto_install)
        if nm_check:
            checks.append(nm_check)
        # 6. .gitignore check
        gitignore_check = ensure_gitignore(detected_dir)
        if gitignore_check:
            checks.append(gitignore_check)
    else:
        checks.append(PreflightCheck(
            name="project_dir", status="warn",
            detail="Could not detect project directory",
        ))

    # 7. PRD story order validation (if prd.json is valid)
    if prd_file.exists():
        try:
            from lib.workflow_guard import validate_story_order
            ok, first_pending, violation = validate_story_order(prd_file)
            result = {"ok": ok, "violation": violation}
            if result.get("ok", True):
                checks.append(PreflightCheck(
                    name="prd_order", status="pass",
                    detail="Story order is valid",
                ))
            else:
                checks.append(PreflightCheck(
                    name="prd_order", status="fail",
                    detail=result.get("violation", "Unknown order violation"),
                ))
        except Exception as e:
            checks.append(PreflightCheck(
                name="prd_order", status="warn",
                detail=f"Could not validate story order: {e}",
            ))

    # 8. Auto-populate empty descriptions
    if prd_file.exists():
        pop_result = auto_populate_descriptions(prd_file)
        if pop_result.get("updated", False):
            checks.append(PreflightCheck(
                name="prd_descriptions", status="warn",
                detail=f"Auto-populated {pop_result['stories_updated']} empty description(s) from acceptance criteria",
            ))

    # 9. Story quality gate validation
    if prd_file.exists() and resolved_project_dir:
        try:
            qg_supplemented = validate_story_quality_gates(prd_file, Path(resolved_project_dir))
            if qg_supplemented:
                checks.append(PreflightCheck(
                    name="prd_quality_gates", status="warn",
                    detail=f"Auto-supplemented {len(qg_supplemented)} criteria: {'; '.join(qg_supplemented[:3])}{'...' if len(qg_supplemented) > 3 else ''}",
                ))
            else:
                checks.append(PreflightCheck(
                    name="prd_quality_gates", status="pass",
                    detail="All stories have required quality gates in acceptance criteria",
                ))
        except Exception as e:
            checks.append(PreflightCheck(
                name="prd_quality_gates", status="warn",
                detail=f"Could not validate quality gates: {e}",
            ))

    # Determine overall result
    has_fail = any(c.status == "fail" for c in checks)
    project_name = os.path.basename(resolved_project_dir) if resolved_project_dir else ""

    return PreflightResult(
        ok=not has_fail,
        checks=checks,
        project_dir=resolved_project_dir,
        project_name=project_name,
    )


def detect_project_dir(
    runtime_dir: Path,
    templates_dir: Path | None = None,
    project_dir: str | None = None,
) -> Path | None:
    """Detect project directory using multi-strategy approach.

    Strategy 1: Use PROJECT_DIR if provided
    Strategy 2: Extract project name from runtime_dir path (workspace/.ralph/projects/<name>/)
    Strategy 3: Check if runtime_dir's parent is a project
    Strategy 4: Derive from tmux session name
    Strategy 5: Scan sibling directories
    """
    # Strategy 1: Explicit
    if project_dir:
        p = Path(project_dir)
        if p.is_dir():
            return p

    # Strategy 2: Extract project name from runtime_dir path
    # runtime_dir = workspace/.ralph/projects/<name>/
    if runtime_dir.name and runtime_dir.parent.name == "projects":
        workspace = runtime_dir.parent.parent.parent  # workspace/.ralph/projects/<name> -> workspace/
        candidate = workspace / "projects" / runtime_dir.name
        if candidate.is_dir():
            return candidate

    # Strategy 3: Parent of runtime_dir (single-project layout)
    parent = runtime_dir.parent
    if (parent / ".git").is_dir() or (parent / "package.json").is_file() or (parent / "backend").is_dir():
        return parent

    # Strategy 4: tmux session name
    tmux = os.environ.get("TMUX", "")
    if tmux:
        # Try to extract from tmux session name
        try:
            result = subprocess.run(
                ["tmux", "display-message", "-p", "#S"],
                capture_output=True, text=True, timeout=2,
            )
            if result.returncode == 0:
                session_name = result.stdout.strip()
                if session_name.startswith("ralph-"):
                    candidate_name = session_name[len("ralph-"):]
                    # Try workspace/projects/<name>/
                    if runtime_dir.name and runtime_dir.parent.name == "projects":
                        workspace = runtime_dir.parent.parent.parent
                        candidate = workspace / "projects" / candidate_name
                    else:
                        candidate = parent / candidate_name
                    if candidate.is_dir() and (
                        (candidate / ".git").is_dir()
                        or (candidate / "package.json").is_file()
                        or (candidate / "backend").is_dir()
                        or (candidate / "frontend").is_dir()
                    ):
                        return candidate
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    # Strategy 5: Scan sibling directories
    if parent.is_dir():
        for candidate in sorted(parent.iterdir()):
            if not candidate.is_dir():
                continue
            if (
                (candidate / ".git").is_dir()
                or (candidate / "package.json").is_file()
                or (candidate / "backend").is_dir()
                or (candidate / "frontend").is_dir()
            ):
                return candidate

    return None


def check_node_modules(
    project_dir: Path,
    auto_install: bool = False,
) -> PreflightCheck | None:
    """Check if node_modules exist; optionally auto-install."""
    issues: list[str] = []

    for subdir in ("backend", "frontend"):
        subdir_path = project_dir / subdir
        if subdir_path.is_dir() and not (subdir_path / "node_modules").is_dir():
            if auto_install:
                try:
                    subprocess.run(
                        ["npm", "install"], cwd=str(subdir_path),
                        capture_output=True, text=True, timeout=300,
                    )
                    issues.append(f"{subdir}: auto-installed")
                except Exception as e:
                    issues.append(f"{subdir}: auto-install failed ({e})")
            else:
                issues.append(f"{subdir}: node_modules missing (set RALPH_AUTO_INSTALL=1 to auto-install)")

    if not issues:
        return None

    status = "warn"
    return PreflightCheck(
        name="node_modules", status=status,
        detail="; ".join(issues),
    )


def ensure_gitignore(project_dir: Path) -> PreflightCheck | None:
    """No-op — projects no longer have .ralph/ directories."""
    return None


def auto_populate_descriptions(prd_file: Path) -> dict[str, Any]:
    """Fill empty story descriptions from acceptance criteria.

    Returns: {"updated": bool, "stories_updated": int}
    """
    try:
        data = json.loads(prd_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {"updated": False, "stories_updated": 0}

    stories = data.get("userStories", [])
    updated = 0
    for story in stories:
        desc = story.get("description", "")
        criteria = story.get("acceptanceCriteria", [])
        if (not desc or desc.strip() == "") and criteria:
            story["description"] = "Acceptance criteria:\n" + "\n".join(f"  - {c}" for c in criteria)
            updated += 1

    if updated > 0:
        tmp = prd_file.with_suffix(prd_file.suffix + ".tmp")
        try:
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp.rename(prd_file)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    return {"updated": updated > 0, "stories_updated": updated}


_RULES_DIR = Path(__file__).parent.parent.parent / ".claude" / "rules"


def validate_story_quality_gates(
    prd_file: Path, project_dir: Path
) -> list[str]:
    """Check and auto-supplement story acceptance criteria against extensible rules.

    Reads prd.json, supplements missing criteria, writes back if changed.
    Returns list of human-readable supplement descriptions (empty if none).
    """
    try:
        data = json.loads(prd_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return []

    stories = data.get("userStories", [])
    if not stories:
        return []

    supplemented: list[str] = []
    try:
        from lib.rule_loader import supplement_story_criteria
        rules_dir = _RULES_DIR if _RULES_DIR.is_dir() else None
        if rules_dir:
            for story in stories:
                supplemented.extend(supplement_story_criteria(story, project_dir, rules_dir))
    except Exception:
        # Fallback: hardcoded lint supplement when rule_loader is unavailable
        for story in stories:
            sid = story.get("id", "unknown")
            criteria_raw = story.get("acceptanceCriteria", [])
            criteria_lower = [str(c).lower() for c in criteria_raw]
            is_code_story = not str(sid).startswith(("DOC", "CONFIG", "SETUP", "INIT"))
            if is_code_story and not any("lint" in c for c in criteria_lower):
                criterion = "Run lint command and fix all errors"
                criteria_raw.append(criterion)
                supplemented.append(f"{sid}: added '{criterion}'")

    if supplemented:
        tmp = prd_file.with_suffix(prd_file.suffix + ".tmp")
        try:
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp.rename(prd_file)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    return supplemented
