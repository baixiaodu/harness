"""Tests for harness.skill_manager — conflict detection and resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.skill_manager import (
    ConflictReport,
    SkillDef,
    _is_conflicting,
    _parse_skill,
    _triggers_for,
    backup_conflicting_skills,
    detect_conflicts,
    format_conflict_report,
    restore_skills,
)


# ---------------------------------------------------------------------------
# TestParseSkill
# ---------------------------------------------------------------------------


class TestParseSkill:
    def test_valid_frontmatter(self, tmp_path: Path):
        skill_dir = tmp_path / "my-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            "---\nname: My Skill\ndescription: Does things\n---\nContent\n",
            encoding="utf-8",
        )
        result = _parse_skill(skill_dir, is_user_level=False)
        assert result is not None
        assert result.name == "My Skill"
        assert result.description == "does things"
        assert result.is_user_level is False

    def test_no_skill_md_returns_none(self, tmp_path: Path):
        skill_dir = tmp_path / "empty"
        skill_dir.mkdir()
        assert _parse_skill(skill_dir, is_user_level=True) is None

    def test_empty_frontmatter_uses_dirname(self, tmp_path: Path):
        skill_dir = tmp_path / "my-cool-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("---\n---\nContent\n", encoding="utf-8")
        result = _parse_skill(skill_dir, is_user_level=True)
        assert result is not None
        assert result.name == "my-cool-skill"
        assert result.description == ""

    def test_multiline_description_pipe(self, tmp_path: Path):
        skill_dir = tmp_path / "multi"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            "---\nname: Multi\ndescription: |\n Line one\n Line two\n---\n",
            encoding="utf-8",
        )
        result = _parse_skill(skill_dir, is_user_level=False)
        assert result is not None
        assert "line one" in result.description
        assert "line two" in result.description

    def test_no_frontmatter_uses_dirname(self, tmp_path: Path):
        skill_dir = tmp_path / "bare-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("Just content\n", encoding="utf-8")
        result = _parse_skill(skill_dir, is_user_level=False)
        assert result is not None
        assert result.name == "bare-skill"
        assert result.description == ""

    def test_quoted_values_stripped(self, tmp_path: Path):
        skill_dir = tmp_path / "quoted"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            '---\nname: "Quoted Name"\ndescription: \'Single Quoted\'\n---\n',
            encoding="utf-8",
        )
        result = _parse_skill(skill_dir, is_user_level=False)
        assert result is not None
        assert result.name == "Quoted Name"
        assert result.description == "single quoted"


# ---------------------------------------------------------------------------
# TestDiscoverSkills
# ---------------------------------------------------------------------------


class TestDiscoverSkills:
    def test_discover_multiple_skills(self, tmp_path: Path, skill_dir_factory):
        skills_dir = tmp_path / ".claude" / "skills"
        skills_dir.mkdir(parents=True)
        skill_dir_factory(skills_dir, "skill-a", skill_name="A", description="Skill A")
        skill_dir_factory(skills_dir, "skill-b", skill_name="B", description="Skill B")
        skills = []
        for item in skills_dir.iterdir():
            from harness.skill_manager import _discover_skills

            result = _discover_skills(tmp_path, is_user_level=False)
            skills = result
            break
        assert len(skills) == 2

    def test_discover_empty_directory(self, tmp_path: Path):
        from harness.skill_manager import _discover_skills

        (tmp_path / ".claude" / "skills").mkdir(parents=True)
        assert _discover_skills(tmp_path, is_user_level=False) == []

    def test_no_skills_dir(self, tmp_path: Path):
        from harness.skill_manager import _discover_skills

        assert _discover_skills(tmp_path, is_user_level=False) == []

    def test_skips_hidden_dirs(self, tmp_path: Path, skill_dir_factory):
        from harness.skill_manager import _discover_skills

        skills_dir = tmp_path / ".claude" / "skills"
        skills_dir.mkdir(parents=True)
        skill_dir_factory(skills_dir, ".hidden-skill", skill_name="Hidden", description="Hidden")
        skill_dir_factory(skills_dir, "visible-skill", skill_name="Visible", description="Visible")
        result = _discover_skills(tmp_path, is_user_level=False)
        names = [s.name for s in result]
        assert "Hidden" not in names  # .hidden dirs are skipped
        assert "Visible" in names

    def test_skips_bak_dirs(self, tmp_path: Path, skill_dir_factory):
        from harness.skill_manager import _discover_skills

        skills_dir = tmp_path / ".claude" / "skills"
        skills_dir.mkdir(parents=True)
        skill_dir_factory(skills_dir, "active-skill", skill_name="Active", description="Active")
        skills_dir.joinpath("old.bak").mkdir()
        result = _discover_skills(tmp_path, is_user_level=False)
        assert len(result) == 1
        assert result[0].name == "Active"


# ---------------------------------------------------------------------------
# TestTriggersFor
# ---------------------------------------------------------------------------


class TestTriggersFor:
    def test_known_skill_returns_triggers(self):
        skill = SkillDef(name="prd", description="", source_dir=Path("/tmp"), is_user_level=False)
        triggers = _triggers_for(skill)
        assert "prd" in triggers
        assert "product requirements document" in triggers

    def test_unknown_skill_fallback(self):
        skill = SkillDef(name="my-custom-skill", description="", source_dir=Path("/tmp"), is_user_level=False)
        triggers = _triggers_for(skill)
        assert triggers == {"my custom skill"}

    def test_all_domain_triggers_non_empty(self):
        from harness.skill_manager import _DOMAIN_TRIGGERS

        for key, triggers in _DOMAIN_TRIGGERS.items():
            assert len(triggers) > 0, f"_DOMAIN_TRIGGERS[{key}] is empty"


# ---------------------------------------------------------------------------
# TestIsConflicting
# ---------------------------------------------------------------------------


class TestIsConflicting:
    def test_exact_name_match(self):
        harness = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        user = SkillDef(name="prd", description="unrelated stuff", source_dir=Path("/b"), is_user_level=True)
        assert _is_conflicting(harness, user) is True

    def test_exact_name_case_insensitive(self):
        harness = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        user = SkillDef(name="PRD", description="", source_dir=Path("/b"), is_user_level=True)
        assert _is_conflicting(harness, user) is True

    def test_multi_word_trigger_in_description(self):
        harness = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        user = SkillDef(name="other", description="write prd for features", source_dir=Path("/b"), is_user_level=True)
        assert _is_conflicting(harness, user) is True

    def test_single_word_trigger_respects_boundary(self):
        harness = SkillDef(name="implement", description="", source_dir=Path("/a"), is_user_level=False)
        user = SkillDef(name="other", description="implementation plan", source_dir=Path("/b"), is_user_level=True)
        assert _is_conflicting(harness, user) is False

        user2 = SkillDef(name="other2", description="implement stuff", source_dir=Path("/c"), is_user_level=True)
        assert _is_conflicting(harness, user2) is True

    def test_no_overlap_not_conflict(self):
        harness = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        user = SkillDef(name="deploy", description="deploy to production", source_dir=Path("/b"), is_user_level=True)
        assert _is_conflicting(harness, user) is False


# ---------------------------------------------------------------------------
# TestDetectConflicts
# ---------------------------------------------------------------------------


class TestDetectConflicts:
    def test_no_user_skills_no_conflicts(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr("harness.skill_manager._USER_SKILLS_DIR", tmp_path / "nonexistent")
        report = detect_conflicts(tmp_path)
        assert report.conflicts == []

    def test_conflicting_user_skill_detected(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, skill_dir_factory):
        user_skills = tmp_path / "user-skills"
        user_skills.mkdir()
        monkeypatch.setattr("harness.skill_manager._USER_SKILLS_DIR", user_skills)

        project_skills = tmp_path / "project" / ".claude" / "skills"
        project_skills.mkdir(parents=True)
        skill_dir_factory(project_skills, "prd", skill_name="prd", description="Create PRD")

        skill_dir_factory(user_skills, "user-prd", skill_name="User PRD", description="write prd for stuff")

        report = detect_conflicts(tmp_path / "project")
        assert len(report.conflicts) >= 1

    def test_non_conflicting_skills_not_reported(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, skill_dir_factory):
        user_skills = tmp_path / "user-skills"
        user_skills.mkdir()
        monkeypatch.setattr("harness.skill_manager._USER_SKILLS_DIR", user_skills)

        skill_dir_factory(user_skills, "deploy", skill_name="Deploy", description="deploy to cloud")
        monkeypatch.chdir(tmp_path)
        report = detect_conflicts(tmp_path)
        assert report.conflicts == []


# ---------------------------------------------------------------------------
# TestBackupConflictingSkills
# ---------------------------------------------------------------------------


class TestBackupConflictingSkills:
    def test_backup_moves_directory(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        backup_dir = tmp_path / "backup"
        user_skill_dir = tmp_path / "skills" / "conflicting"
        user_skill_dir.mkdir(parents=True)
        (user_skill_dir / "SKILL.md").write_text("---\nname: bad\n---\n", encoding="utf-8")

        monkeypatch.setattr("harness.skill_manager._BACKUP_DIR", backup_dir)

        harness_skill = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        user_skill = SkillDef(name="prd", description="", source_dir=user_skill_dir, is_user_level=True)
        report = ConflictReport(conflicts=[(harness_skill, user_skill)], backed_up=[], skipped=[])

        result = backup_conflicting_skills(report)
        assert user_skill_dir in result.backed_up
        assert (backup_dir / "conflicting").exists()

    def test_dry_run_does_not_move(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        backup_dir = tmp_path / "backup"
        user_skill_dir = tmp_path / "skills" / "conflicting"
        user_skill_dir.mkdir(parents=True)

        monkeypatch.setattr("harness.skill_manager._BACKUP_DIR", backup_dir)

        harness_skill = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        user_skill = SkillDef(name="prd", description="", source_dir=user_skill_dir, is_user_level=True)
        report = ConflictReport(conflicts=[(harness_skill, user_skill)], backed_up=[], skipped=[])

        result = backup_conflicting_skills(report, dry_run=True)
        assert user_skill_dir in result.backed_up
        assert not (backup_dir / "conflicting").exists()

    def test_skips_existing_backup(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        backup_dir = tmp_path / "backup"
        backup_dir.mkdir()
        (backup_dir / "conflicting").mkdir()

        user_skill_dir = tmp_path / "skills" / "conflicting"
        user_skill_dir.mkdir(parents=True)

        monkeypatch.setattr("harness.skill_manager._BACKUP_DIR", backup_dir)

        harness_skill = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        user_skill = SkillDef(name="prd", description="", source_dir=user_skill_dir, is_user_level=True)
        report = ConflictReport(conflicts=[(harness_skill, user_skill)], backed_up=[], skipped=[])

        result = backup_conflicting_skills(report)
        assert user_skill_dir in result.skipped

    def test_deduplicates_same_user_skill(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        backup_dir = tmp_path / "backup"
        user_skill_dir = tmp_path / "skills" / "conflicting"
        user_skill_dir.mkdir(parents=True)

        monkeypatch.setattr("harness.skill_manager._BACKUP_DIR", backup_dir)

        hs1 = SkillDef(name="prd", description="", source_dir=Path("/a"), is_user_level=False)
        hs2 = SkillDef(name="implement", description="", source_dir=Path("/b"), is_user_level=False)
        us = SkillDef(name="prd", description="implement things", source_dir=user_skill_dir, is_user_level=True)
        report = ConflictReport(conflicts=[(hs1, us), (hs2, us)], backed_up=[], skipped=[])

        result = backup_conflicting_skills(report)
        assert len(result.backed_up) == 1


# ---------------------------------------------------------------------------
# TestRestoreSkills
# ---------------------------------------------------------------------------


class TestRestoreSkills:
    def test_restore_moves_back(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        user_skills_dir = tmp_path / "skills"
        user_skills_dir.mkdir()
        backup_dir = tmp_path / "backup"
        backup_dir.mkdir()
        (backup_dir / "my-skill").mkdir()

        monkeypatch.setattr("harness.skill_manager._USER_SKILLS_DIR", user_skills_dir)
        monkeypatch.setattr("harness.skill_manager._BACKUP_DIR", backup_dir)

        restored = restore_skills()
        assert len(restored) == 1
        assert (user_skills_dir / "my-skill").exists()

    def test_restore_skips_existing_target(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        user_skills_dir = tmp_path / "skills"
        user_skills_dir.mkdir()
        (user_skills_dir / "my-skill").mkdir()
        backup_dir = tmp_path / "backup"
        backup_dir.mkdir()
        (backup_dir / "my-skill").mkdir()

        monkeypatch.setattr("harness.skill_manager._USER_SKILLS_DIR", user_skills_dir)
        monkeypatch.setattr("harness.skill_manager._BACKUP_DIR", backup_dir)

        restored = restore_skills()
        assert restored == []

    def test_restore_empty_backup_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        backup_dir = tmp_path / "backup"
        backup_dir.mkdir()
        user_skills_dir = tmp_path / "skills"
        user_skills_dir.mkdir()

        monkeypatch.setattr("harness.skill_manager._USER_SKILLS_DIR", user_skills_dir)
        monkeypatch.setattr("harness.skill_manager._BACKUP_DIR", backup_dir)

        assert restore_skills() == []


# ---------------------------------------------------------------------------
# TestFormatConflictReport
# ---------------------------------------------------------------------------


class TestFormatConflictReport:
    def test_no_conflicts_message(self):
        report = ConflictReport(conflicts=[], backed_up=[], skipped=[])
        text = format_conflict_report(report)
        assert "No conflicts detected" in text

    def test_conflict_report_includes_names(self):
        hs = SkillDef(name="prd", description="", source_dir=Path("/project"), is_user_level=False)
        us = SkillDef(name="user-prd", description="write prd", source_dir=Path("/user"), is_user_level=True)
        report = ConflictReport(conflicts=[(hs, us)], backed_up=[], skipped=[])
        text = format_conflict_report(report)
        assert "user-prd" in text
        assert "prd" in text

    def test_report_shows_backed_up(self):
        hs = SkillDef(name="prd", description="", source_dir=Path("/project"), is_user_level=False)
        us = SkillDef(name="user-prd", description="write prd", source_dir=Path("/user"), is_user_level=True)
        report = ConflictReport(
            conflicts=[(hs, us)],
            backed_up=[Path("/user/skills/old-prd")],
            skipped=[],
        )
        text = format_conflict_report(report)
        assert "old-prd" in text

    def test_report_shows_skipped(self):
        hs = SkillDef(name="prd", description="", source_dir=Path("/project"), is_user_level=False)
        us = SkillDef(name="user-prd", description="write prd", source_dir=Path("/user"), is_user_level=True)
        report = ConflictReport(
            conflicts=[(hs, us)],
            backed_up=[],
            skipped=[Path("/user/skills/existing")],
        )
        text = format_conflict_report(report)
        assert "existing" in text
