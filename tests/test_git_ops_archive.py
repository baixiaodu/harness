"""Regression tests for git_ops.archive_on_branch_change.

The phase-skip bug: Ralph multi-phase mode would copy a NEW phase's PRD into
state/prd.json while LAST_BRANCH_FILE still held the OLD phase's branch. The
ensuing archive call would shutil.move the just-copied PRD into the OLD
branch's archive folder, leaving state/prd.json missing and causing the next
PENDING_CHECK to falsely report "All stories already complete".

The fix (in ralph-phases.sh) writes LAST_BRANCH_FILE to the new branch right
after the PRD copy. These tests pin the contract:
- matching branch => no archive, prd stays put
- mismatched branch => archive happens
- missing last-branch file => first run, no archive
"""

from __future__ import annotations

import json
from pathlib import Path

from lib import git_ops


def _write_prd(prd_path: Path, branch: str, *, phase: int = 1) -> None:
    """Write a minimal PRD with branchName=branch and phase=phase."""
    prd_path.write_text(
        json.dumps(
            {
                "projectName": "test-app",
                "branchName": branch,
                "phase": phase,
                "userStories": [
                    {"id": "US-001", "passes": False, "title": "t"},
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )


class TestArchiveOnBranchChange:
    def test_matching_branch_keeps_prd_in_place(self, tmp_path: Path) -> None:
        """When LAST_BRANCH_FILE matches PRD.branchName, no archive runs."""
        prd_file = tmp_path / "prd.json"
        last_branch_file = tmp_path / ".last-branch"
        archive_dir = tmp_path / "archives"
        _write_prd(prd_file, "feat/phase3-foo", phase=3)
        last_branch_file.write_text("feat/phase3-foo", encoding="utf-8")

        result = git_ops.archive_on_branch_change(
            prd_file, last_branch_file, archive_dir,
        )

        assert result["archived"] is False
        assert prd_file.exists(), "prd.json must survive same-branch call"
        # last-branch file content should still be the current branch
        assert last_branch_file.read_text(encoding="utf-8").strip() == "feat/phase3-foo"

    def test_missing_last_branch_file_writes_and_does_not_archive(
        self, tmp_path: Path,
    ) -> None:
        """First run: LAST_BRANCH_FILE doesn't exist — record current branch, no archive."""
        prd_file = tmp_path / "prd.json"
        last_branch_file = tmp_path / ".last-branch"  # does not exist
        archive_dir = tmp_path / "archives"
        _write_prd(prd_file, "feat/phase1-init", phase=1)

        result = git_ops.archive_on_branch_change(
            prd_file, last_branch_file, archive_dir,
        )

        assert result["archived"] is False
        assert prd_file.exists()
        assert last_branch_file.exists(), "should record current branch for next call"
        assert last_branch_file.read_text(encoding="utf-8").strip() == "feat/phase1-init"

    def test_mismatched_branch_archives_and_moves_prd(self, tmp_path: Path) -> None:
        """Cross-branch invocation outside an intentional phase transition.

        This is the original 'genuine archive' case — when the user restarts
        Ralph on a different branch, the leftover prd.json should be archived.
        """
        prd_file = tmp_path / "prd.json"
        last_branch_file = tmp_path / ".last-branch"
        archive_dir = tmp_path / "archives"
        _write_prd(prd_file, "feat/phase4-bar", phase=4)
        last_branch_file.write_text("feat/phase3-foo", encoding="utf-8")

        result = git_ops.archive_on_branch_change(
            prd_file, last_branch_file, archive_dir,
        )

        assert result["archived"] is True
        assert result["old_branch"] == "feat/phase3-foo"
        assert result["new_branch"] == "feat/phase4-bar"
        assert not prd_file.exists(), "moved into archive folder"
        archive_folder = Path(result["archive_folder"])
        assert (archive_folder / "prd.json").exists()
        # Folder name strips the feat/N- prefix per git_ops regex
        assert archive_folder.name == "phase3-foo"

    def test_phase_transition_with_explicit_branch_sync_does_not_archive(
        self, tmp_path: Path,
    ) -> None:
        """Regression: ralph-phases.sh fix path.

        After cp PHASE_PRD → PRD_FILE, ralph-phases.sh now also writes the new
        branch to LAST_BRANCH_FILE. The subsequent ralph.sh archive call must
        treat the transition as 'no-op' and leave prd.json intact so
        PENDING_CHECK can read it.
        """
        prd_file = tmp_path / "prd.json"
        last_branch_file = tmp_path / ".last-branch"
        archive_dir = tmp_path / "archives"
        # Simulate end of Phase 2: ralph.sh wrote phase 2 branch to LAST_BRANCH_FILE
        last_branch_file.write_text("feat/phase2-bar", encoding="utf-8")
        # Simulate ralph-phases.sh: cp phase 3 PRD to active slot
        _write_prd(prd_file, "feat/phase3-baz", phase=3)
        # ralph-phases.sh fix: also update LAST_BRANCH_FILE to the new branch
        last_branch_file.write_text("feat/phase3-baz", encoding="utf-8")

        # Now ralph.sh kicks in and calls archive_on_branch_change
        result = git_ops.archive_on_branch_change(
            prd_file, last_branch_file, archive_dir,
        )

        assert result["archived"] is False, (
            "phase transition must NOT archive the freshly-copied PRD"
        )
        assert prd_file.exists(), "prd.json must remain readable for PENDING_CHECK"
        # And it still contains the new phase's stories
        data = json.loads(prd_file.read_text(encoding="utf-8"))
        assert data["phase"] == 3
        assert data["branchName"] == "feat/phase3-baz"
