"""Skill conflict detection and resolution for harness.

Ensures project-level skills (workspace/.claude/skills/) take precedence over
user-level skills (~/.claude/skills/) by detecting and optionally backing up
conflicting user skills.

Claude Code loads skills from multiple sources:
  1. Project-level: <cwd>/.claude/skills/     (highest load priority)
  2. User-level:    ~/.claude/skills/
  3. Plugin-level:  ~/.claude/plugins/.../skills/

However, skill SELECTION is based on description text matching, not load order.
A user-level skill with a broad description can "steal" invocations that should
route to a project-level skill. This module detects and resolves such conflicts.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SkillDef:
    """Parsed skill definition from SKILL.md frontmatter."""

    name: str
    description: str
    source_dir: Path
    is_user_level: bool


@dataclass
class ConflictReport:
    """Result of a conflict scan."""

    conflicts: list[tuple[SkillDef, SkillDef]]  # (harness_skill, conflicting_user_skill)
    backed_up: list[Path]
    skipped: list[Path]


# Primary trigger phrases for each harness skill.
# A user-level skill is flagged as conflicting ONLY if:
#   1. It has the exact same name, OR
#   2. Its description contains one of these specific trigger phrases
#      (broad keywords like "review" or "browser" are intentionally excluded
#       to avoid false positives).
_DOMAIN_TRIGGERS: dict[str, set[str]] = {
    "universal-plan": {
        "universal plan",
        "universal-plan",
        "拆解",
        "拆分任务",
        "设计方案",
        "给我个计划",
        "requirement decomposition",
        "implementation plan",
        "break down any requirement",
    },
    "prd": {
        "prd",
        "product requirements document",
        "product requirement",
        "requirements doc",
        "write prd",
        "create a prd",
    },
    "implement": {
        "implement",
        "执行",
        "实施",
        "coding agent",
        "write code",
        "develop feature",
    },
    "bootstrap": {
        "bootstrap",
        "init workspace",
        "setup harness",
        "初始化",
    },
    "ralph": {
        "ralph",
        "ralph agent",
        "agent orchestration",
        "autonomous loop",
    },
    "agent-browser": {
        "agent-browser",
        "agent browser",
        "browser qa",
        "ui verification",
        "visual fidelity",
    },
    "create-project": {
        "create-project",
        "create project",
        "new project",
        "scaffold project",
    },
    "ci-check": {
        "ci-check",
        "ci check",
        "continuous integration",
        "github action",
    },
    "quality-gate": {
        "quality-gate",
        "quality gate",
        "pre-commit check",
        "coverage threshold",
    },
    "issue-triage": {
        "issue-triage",
        "issue triage",
        "bug triage",
        "backlog rank",
    },
    "strategy-review": {
        "strategy-review",
        "strategy review",
        "strategic proposal",
        "architecture review",
    },
    "ready-state": {
        "ready-state",
        "ready state",
        "pre-flight checklist",
        "before coding",
    },
    "merge-completed": {
        "merge-completed",
        "merge completed",
        "finish branch",
        "land and deploy",
    },
}

_USER_SKILLS_DIR = Path.home() / ".claude" / "skills"
_BACKUP_DIR = _USER_SKILLS_DIR / ".harness-backup"


def _parse_skill(skill_dir: Path, is_user_level: bool) -> SkillDef | None:
    """Read SKILL.md frontmatter and return SkillDef."""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return None

    text = skill_md.read_text(encoding="utf-8")
    name = ""
    description = ""

    # Simple frontmatter parser
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            frontmatter = parts[1]
            for line in frontmatter.splitlines():
                line = line.strip()
                if line.startswith("name:"):
                    name = line.split(":", 1)[1].strip().strip('"').strip("'")
                elif line.startswith("description:"):
                    desc_start = line.split(":", 1)[1].strip().strip('"').strip("'")
                    description = desc_start
                    # Handle multi-line descriptions (YAML | or >)
                    if desc_start in ("|", ">"):
                        desc_lines = []
                        in_desc = False
                        for fl in frontmatter.splitlines():
                            if in_desc and fl.startswith(" "):
                                desc_lines.append(fl.strip())
                            elif "description:" in fl:
                                in_desc = True
                            elif in_desc:
                                break
                        description = " ".join(desc_lines)

    if not name:
        name = skill_dir.name

    return SkillDef(
        name=name,
        description=description.lower(),
        source_dir=skill_dir,
        is_user_level=is_user_level,
    )


def _discover_skills(root: Path, is_user_level: bool) -> list[SkillDef]:
    """Discover all skills under root/.claude/skills/."""
    skills_dir = root / ".claude" / "skills"
    if not skills_dir.is_dir():
        return []

    skills: list[SkillDef] = []
    for item in skills_dir.iterdir():
        if item.is_dir() and not item.name.startswith(".") and not item.name.endswith(".bak"):
            skill = _parse_skill(item, is_user_level)
            if skill:
                skills.append(skill)
    return skills


def _triggers_for(skill: SkillDef) -> set[str]:
    """Extract trigger phrases for a harness skill."""
    if skill.name in _DOMAIN_TRIGGERS:
        return _DOMAIN_TRIGGERS[skill.name]
    # Fallback: derive from name itself
    return {skill.name.lower().replace("-", " ")}


def _is_conflicting(harness_skill: SkillDef, user_skill: SkillDef) -> bool:
    """Determine if a user-level skill conflicts with a harness skill.

    Conflict criteria (conservative — avoid false positives):
      1. Exact same name = definite conflict
      2. User skill description contains one of the harness skill's
         specific trigger phrases (with word boundaries for single-word triggers)
    """
    # Exact name match = definite conflict
    if harness_skill.name.lower() == user_skill.name.lower():
        return True

    # Trigger phrase overlap in description
    triggers = _triggers_for(harness_skill)
    user_desc = user_skill.description.lower()

    for trigger in triggers:
        t = trigger.lower()
        if " " in t:
            # Multi-word phrase: substring match
            if t in user_desc:
                return True
        else:
            # Single word: require word boundaries to avoid
            # "implement" matching "implementation"
            import re
            pattern = r"\b" + re.escape(t) + r"\b"
            if re.search(pattern, user_desc):
                return True

    return False


def _discover_user_skills() -> list[SkillDef]:
    """Discover all user-level skills under ~/.claude/skills/."""
    if not _USER_SKILLS_DIR.is_dir():
        return []

    skills: list[SkillDef] = []
    for item in _USER_SKILLS_DIR.iterdir():
        if item.is_dir() and not item.name.startswith(".") and not item.name.endswith(".bak"):
            skill = _parse_skill(item, is_user_level=True)
            if skill:
                skills.append(skill)
    return skills


def detect_conflicts(project_skills_root: Path) -> ConflictReport:
    """Scan for conflicts between project skills and user-level skills.

    Returns a report of (harness_skill, user_skill) pairs that conflict.
    """
    harness_skills = _discover_skills(project_skills_root, is_user_level=False)
    user_skills = _discover_user_skills()

    conflicts: list[tuple[SkillDef, SkillDef]] = []
    for hs in harness_skills:
        for us in user_skills:
            if _is_conflicting(hs, us):
                conflicts.append((hs, us))

    return ConflictReport(conflicts=conflicts, backed_up=[], skipped=[])


def backup_conflicting_skills(report: ConflictReport, dry_run: bool = False) -> ConflictReport:
    """Move conflicting user-level skills to backup directory.

    Returns an updated report with backed_up and skipped lists.
    """
    _BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    backed_up: list[Path] = []
    skipped: list[Path] = []

    # Only process each user skill once (deduplicate)
    seen: set[Path] = set()
    for _, user_skill in report.conflicts:
        if user_skill.source_dir in seen:
            continue
        seen.add(user_skill.source_dir)

        backup_target = _BACKUP_DIR / user_skill.source_dir.name

        if backup_target.exists():
            skipped.append(user_skill.source_dir)
            continue

        if not dry_run:
            shutil.move(str(user_skill.source_dir), str(backup_target))

        backed_up.append(user_skill.source_dir)

    report.backed_up = backed_up
    report.skipped = skipped
    return report


def restore_skills() -> list[Path]:
    """Restore all skills from backup directory to user skills dir.

    Returns list of restored paths.
    """
    if not _BACKUP_DIR.is_dir():
        return []

    restored: list[Path] = []
    for item in _BACKUP_DIR.iterdir():
        if item.is_dir():
            target = _USER_SKILLS_DIR / item.name
            if target.exists():
                continue  # Don't overwrite existing
            shutil.move(str(item), str(target))
            restored.append(target)

    return restored


def format_conflict_report(report: ConflictReport) -> str:
    """Human-readable conflict report."""
    lines: list[str] = []
    lines.append("Skill Conflict Report")
    lines.append("=" * 50)

    if not report.conflicts:
        lines.append("No conflicts detected. Project skills will route correctly.")
        return "\n".join(lines)

    lines.append(f"Found {len(report.conflicts)} conflict(s) with user-level skills:\n")

    seen: set[str] = set()
    for harness_skill, user_skill in report.conflicts:
        key = f"{harness_skill.name} vs {user_skill.name}"
        if key in seen:
            continue
        seen.add(key)

        lines.append(f"  [CONFLICT] {user_skill.name}")
        lines.append(f"    User skill:   {user_skill.source_dir}")
        lines.append(f"    Conflicts with harness skill: {harness_skill.name}")
        lines.append("")

    if report.backed_up:
        lines.append("Backed up to ~/.claude/skills/.harness-backup/:")
        for p in report.backed_up:
            lines.append(f"  - {p.name}")

    if report.skipped:
        lines.append("Skipped (already in backup):")
        for p in report.skipped:
            lines.append(f"  - {p.name}")

    lines.append("")
    lines.append("Recommendation: Backed-up skills are disabled. If you need them back,")
    lines.append("run: harness doctor --restore-skills")

    return "\n".join(lines)
