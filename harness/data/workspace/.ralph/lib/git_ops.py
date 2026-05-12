"""Git operations for Ralph — commit, stash, archive, branch management.

All functions accept typed Python arguments and return plain dicts
(side-effectful operations don't need schema persistence).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


def auto_commit_story(project_dir: Path, story_id: str, story_title: str,
                      prev_hash: str = "", expected_branch: str = "") -> dict[str, Any]:
    """Stage all changes and commit for a completed story.

    If prev_hash is provided and HEAD has advanced since then, checks whether
    Claude already committed for this story during the iteration.  This avoids
    the false-negative where the working tree is clean (Claude committed) but
    the old logic reported ``committed: False`` and caused a rollback.

    If expected_branch is provided and the current branch does not match,
    attempts to checkout to the expected branch before committing.

    Returns: {"committed": bool, "files_changed": int, "commit_hash": str,
              "pre_committed": bool, "branch_ok": bool, "branch_error": str}
    """
    if not project_dir.is_dir() or not (project_dir / ".git").is_dir():
        return {"committed": False, "files_changed": 0, "commit_hash": "",
                "pre_committed": False, "branch_ok": True, "branch_error": ""}

    # Branch guard: ensure we're on the expected feature branch
    branch_ok = True
    branch_error = ""
    if expected_branch:
        current = current_branch(project_dir)
        if current != expected_branch:
            checkout_result = checkout_branch(project_dir, expected_branch)
            if not checkout_result["ok"]:
                branch_ok = False
                branch_error = f"Expected {expected_branch} but on {current}; checkout failed: {checkout_result['error']}"
                return {"committed": False, "files_changed": 0, "commit_hash": "",
                        "pre_committed": False, "branch_ok": branch_ok, "branch_error": branch_error}

    curr_hash = get_head_hash(project_dir)

    # 1. If HEAD advanced since the iteration started, check whether Claude
    #    already committed for this story.
    if prev_hash and curr_hash and prev_hash != curr_hash:
        log_result = _run_git(
            project_dir,
            ["log", "--oneline", f"{prev_hash}..HEAD"],
        )
        for line in log_result.stdout.splitlines():
            if story_id in line:
                return {
                    "committed": True,
                    "files_changed": -1,
                    "commit_hash": curr_hash,
                    "pre_committed": True,
                    "branch_ok": branch_ok,
                    "branch_error": branch_error,
                }

    # 2. No story-specific commit found — check for uncommitted changes.
    changed = _count_changed_files(project_dir)
    if changed == 0:
        return {"committed": False, "files_changed": 0, "commit_hash": curr_hash,
                "pre_committed": False, "branch_ok": branch_ok, "branch_error": branch_error}

    message = f"feat({story_id}): {story_title}"
    _run_git(project_dir, ["add", "-A"])
    result = _run_git(project_dir, ["commit", "-m", message])

    commit_hash = get_head_hash(project_dir)
    return {"committed": result.returncode == 0, "files_changed": changed,
            "commit_hash": commit_hash, "pre_committed": False,
            "branch_ok": branch_ok, "branch_error": branch_error}


def ensure_gitignore(project_dir: Path, entries: list[str] | None = None) -> dict[str, Any]:
    """Ensure specified entries are in .gitignore (creates file if needed).

    Default entries: [] (no longer adds .ralph/ — projects don't have .ralph/ dirs)
    Returns: {"updated": bool, "entries_added": list[str]}
    """
    if not (project_dir / ".git").is_dir():
        return {"updated": False, "entries_added": []}

    if entries is None:
        entries = []

    gitignore = project_dir / ".gitignore"
    added: list[str] = []

    if gitignore.exists():
        content = gitignore.read_text(encoding="utf-8")
        for entry in entries:
            pattern = re.escape(entry.rstrip("/")).rstrip("/") + "/?"
            if not any(
                line.strip() in (entry, entry.rstrip("/"), entry.rstrip("/") + "/*")
                for line in content.splitlines()
            ):
                added.append(entry)
    else:
        added = list(entries)

    if added:
        with gitignore.open("a" if gitignore.exists() else "w", encoding="utf-8") as f:
            if gitignore.exists():
                f.write("\n")
            f.write("\n".join(added) + "\n")

    return {"updated": len(added) > 0, "entries_added": added}


def archive_on_branch_change(
    prd_file: Path, last_branch_file: Path, archive_dir: Path,
) -> dict[str, Any]:
    """If branch changed since last run, archive prd.json + progress.txt.

    Returns: {"archived": bool, "archive_folder": str, "old_branch": str, "new_branch": str}
    """
    if not prd_file.exists():
        return {"archived": False, "archive_folder": "", "old_branch": "", "new_branch": ""}

    try:
        data = json.loads(prd_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {"archived": False, "archive_folder": "", "old_branch": "", "new_branch": ""}

    current_branch = data.get("branchName", "")
    if not current_branch:
        return {"archived": False, "archive_folder": "", "old_branch": "", "new_branch": ""}

    last_branch = ""
    if last_branch_file.exists():
        last_branch = last_branch_file.read_text(encoding="utf-8").strip()

    if not last_branch or last_branch == current_branch:
        # Update last branch file even if no archive needed
        last_branch_file.write_text(current_branch, encoding="utf-8")
        return {"archived": False, "archive_folder": "", "old_branch": last_branch, "new_branch": current_branch}

    # Archive
    date_str = datetime.now().strftime("%Y-%m-%d")
    folder_name = re.sub(r"^(feat|ralph|agent)/\d+-", "", last_branch)
    archive_folder = archive_dir / date_str / folder_name
    archive_folder.mkdir(parents=True, exist_ok=True)

    moved: list[str] = []
    if prd_file.exists():
        shutil.move(str(prd_file), str(archive_folder / prd_file.name))
        moved.append(prd_file.name)

    progress_file = prd_file.parent / "progress.txt"
    if progress_file.exists():
        shutil.move(str(progress_file), str(archive_folder / progress_file.name))
        moved.append(progress_file.name)

    if last_branch_file.exists():
        shutil.move(str(last_branch_file), str(archive_folder / last_branch_file.name))
        moved.append(last_branch_file.name)

    # Update last branch file
    last_branch_file.write_text(current_branch, encoding="utf-8")

    return {
        "archived": True,
        "archive_folder": str(archive_folder),
        "old_branch": last_branch,
        "new_branch": current_branch,
        "moved": moved,
    }


def archive_session(
    prd_file: Path, progress_file: Path, last_branch_file: Path,
    archive_dir: Path, reason: str = "",
) -> dict[str, Any]:
    """Archive current session artifacts to dated directory.

    Returns: {"archived": bool, "archive_folder": str}
    """
    try:
        data = json.loads(prd_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return {"archived": False, "archive_folder": ""}

    branch = data.get("branchName", "")
    if not branch:
        return {"archived": False, "archive_folder": ""}

    date_str = datetime.now().strftime("%Y-%m-%d")
    folder_name = re.sub(r"^(feat|ralph|agent)/\d+-", "", branch)
    archive_folder = archive_dir / date_str / folder_name

    if (archive_folder / "prd.json").exists():
        return {"archived": False, "archive_folder": str(archive_folder)}

    archive_folder.mkdir(parents=True, exist_ok=True)

    if prd_file.exists():
        shutil.move(str(prd_file), str(archive_folder / prd_file.name))
    if progress_file.exists():
        shutil.move(str(progress_file), str(archive_folder / progress_file.name))
    if last_branch_file.exists():
        shutil.move(str(last_branch_file), str(archive_folder / last_branch_file.name))

    return {"archived": True, "archive_folder": str(archive_folder)}


def check_no_changes(project_dir: Path, last_commit_hash_file: Path) -> dict[str, Any]:
    """Track iterations with zero git changes.

    Returns: {"has_changes": bool, "current_hash": str, "prev_hash": str,
              "consecutive_no_changes_delta": int}
    """
    if not (project_dir / ".git").is_dir():
        return {"has_changes": True, "current_hash": "", "prev_hash": "", "consecutive_no_changes_delta": 0}

    curr_hash = get_head_hash(project_dir)
    prev_hash = ""
    if last_commit_hash_file.exists():
        prev_hash = last_commit_hash_file.read_text(encoding="utf-8").strip()

    # Write current hash for next iteration
    last_commit_hash_file.parent.mkdir(parents=True, exist_ok=True)
    last_commit_hash_file.write_text(curr_hash, encoding="utf-8")

    if prev_hash and prev_hash != curr_hash and curr_hash:
        return {"has_changes": True, "current_hash": curr_hash, "prev_hash": prev_hash, "consecutive_no_changes_delta": 0}

    # Check for uncommitted changes
    result = _run_git(project_dir, ["diff", "--stat", "HEAD", "--", "."])
    has_uncommitted = bool(result.stdout.strip())

    if has_uncommitted:
        return {"has_changes": True, "current_hash": curr_hash, "prev_hash": prev_hash, "consecutive_no_changes_delta": 0}

    return {"has_changes": False, "current_hash": curr_hash, "prev_hash": prev_hash, "consecutive_no_changes_delta": 1}


def get_head_hash(project_dir: Path) -> str:
    """Return current HEAD commit hash, or '' on error."""
    result = _run_git(project_dir, ["rev-parse", "HEAD"])
    if result.returncode == 0:
        return result.stdout.strip()
    return ""


def has_uncommitted_changes(project_dir: Path) -> bool:
    """Check if working tree has any uncommitted changes."""
    result = _run_git(project_dir, ["status", "--porcelain"])
    return bool(result.stdout.strip())


def branch_exists(project_dir: Path, branch_name: str) -> bool:
    """Check if a local or remote-tracking branch exists."""
    # Local branch
    result = _run_git(project_dir, ["branch", "--list", branch_name])
    if branch_name in result.stdout.strip():
        return True
    # Remote-tracking branch (e.g. origin/main)
    remote_result = _run_git(project_dir, ["branch", "--list", "--remote", f"origin/{branch_name}"])
    return f"origin/{branch_name}" in remote_result.stdout.strip()


def current_branch(project_dir: Path) -> str:
    """Return current branch name, or '' if detached HEAD."""
    result = _run_git(project_dir, ["branch", "--show-current"])
    if result.returncode == 0:
        return result.stdout.strip()
    return ""


def ensure_main_branch(project_dir: Path) -> dict[str, Any]:
    """Ensure a main branch exists. Prefer origin/main, then origin/master, then current HEAD.

    Returns: {"created": bool, "branch": str}
    """
    if not project_dir.is_dir() or not (project_dir / ".git").is_dir():
        return {"created": False, "branch": "", "error": "not a git repo"}

    for name in ("main", "master"):
        if _local_branch_exists(project_dir, name):
            return {"created": False, "branch": name}

    # No local main/master — try to create from origin/main or origin/master
    for name in ("main", "master"):
        remote_result = _run_git(project_dir, ["branch", "--list", "--remote", f"origin/{name}"])
        if f"origin/{name}" in remote_result.stdout.strip():
            checkout_result = _run_git(project_dir, ["checkout", "-b", name, f"origin/{name}"])
            return {
                "created": checkout_result.returncode == 0,
                "branch": name,
                "error": checkout_result.stderr if checkout_result.returncode != 0 else "",
            }

    # No remote tracking either — create main from current HEAD
    result = _run_git(project_dir, ["checkout", "-b", "main"])
    return {
        "created": result.returncode == 0,
        "branch": "main",
        "error": result.stderr if result.returncode != 0 else "",
    }


def checkout_branch(project_dir: Path, branch_name: str) -> dict[str, Any]:
    """Checkout an existing branch.

    Returns: {"ok": bool, "branch": str, "error": str}
    """
    if not project_dir.is_dir() or not (project_dir / ".git").is_dir():
        return {"ok": False, "branch": "", "error": "not a git repo"}

    result = _run_git(project_dir, ["checkout", branch_name])
    return {
        "ok": result.returncode == 0,
        "branch": branch_name if result.returncode == 0 else current_branch(project_dir),
        "error": result.stderr if result.returncode != 0 else "",
    }


def _local_branch_exists(project_dir: Path, branch_name: str) -> bool:
    """Check only local branches (excludes remote-tracking refs)."""
    result = _run_git(project_dir, ["branch", "--list", branch_name])
    return branch_name in result.stdout.strip()


def create_feature_branch(
    project_dir: Path,
    branch_name: str,
    base_branch: str = "main",
) -> dict[str, Any]:
    """Create a feature branch from base_branch and check it out.

    If the branch already exists, checks it out instead.
    Ensures base_branch exists locally (falls back to main/master if needed).
    Returns: {"ok": bool, "branch": str, "base": str, "created": bool, "error": str}
    """
    if not project_dir.is_dir() or not (project_dir / ".git").is_dir():
        return {"ok": False, "branch": "", "base": base_branch, "created": False, "error": "not a git repo"}

    # Ensure base branch exists locally (remote-only is not enough for checkout -b)
    if not _local_branch_exists(project_dir, base_branch):
        ensure_result = ensure_main_branch(project_dir)
        base_branch = ensure_result.get("branch", "main")

    # If branch already exists, just checkout
    if _local_branch_exists(project_dir, branch_name):
        result = _run_git(project_dir, ["checkout", branch_name])
        return {
            "ok": result.returncode == 0,
            "branch": branch_name,
            "base": base_branch,
            "created": False,
            "error": result.stderr if result.returncode != 0 else "",
        }

    # Create from base
    result = _run_git(project_dir, ["checkout", "-b", branch_name, base_branch])
    return {
        "ok": result.returncode == 0,
        "branch": branch_name,
        "base": base_branch,
        "created": result.returncode == 0,
        "error": result.stderr if result.returncode != 0 else "",
    }


def merge_feature_branch(
    project_dir: Path,
    branch_name: str,
    message: str = "",
    delete_after: bool = True,
) -> dict[str, Any]:
    """Merge a feature branch into main with --no-ff for comb history.

    On merge failure, aborts the merge to leave main in a clean state.

    Returns: {"ok": bool, "merge_commit": str, "deleted": bool, "error": str}
    """
    if not project_dir.is_dir() or not (project_dir / ".git").is_dir():
        return {"ok": False, "merge_commit": "", "deleted": False, "error": "not a git repo"}

    # Stash any uncommitted changes (including untracked) before switching
    had_uncommitted = has_uncommitted_changes(project_dir)
    if had_uncommitted:
        _run_git(project_dir, ["stash", "push", "--include-untracked", "-m", f"ralph-auto-stash-before-merge-{branch_name}"])

    # Ensure main (or master) exists and get its name
    main_result = ensure_main_branch(project_dir)
    main_branch = main_result.get("branch", "main")

    # Checkout main/master
    checkout_result = _run_git(project_dir, ["checkout", main_branch])
    if checkout_result.returncode != 0:
        if had_uncommitted:
            _run_git(project_dir, ["stash", "pop"])
        return {"ok": False, "merge_commit": "", "deleted": False, "error": checkout_result.stderr}

    merge_msg = message or f"Merge branch '{branch_name}'"
    merge_result = _run_git(project_dir, ["merge", "--no-ff", branch_name, "-m", merge_msg])

    merge_commit = ""
    if merge_result.returncode == 0:
        merge_commit = get_head_hash(project_dir)
    else:
        # Abort the failed merge to leave main in a clean state
        _run_git(project_dir, ["merge", "--abort"])

    deleted = False
    if merge_result.returncode == 0 and delete_after:
        del_result = _run_git(project_dir, ["branch", "-d", branch_name])
        deleted = del_result.returncode == 0

    # Pop stash if we stashed (after merge abort, we're back on main)
    if had_uncommitted:
        _run_git(project_dir, ["stash", "pop"])

    return {
        "ok": merge_result.returncode == 0,
        "merge_commit": merge_commit,
        "deleted": deleted,
        "error": merge_result.stderr if merge_result.returncode != 0 else "",
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _count_changed_files(project_dir: Path) -> int:
    """Count changed files in git working tree."""
    result = _run_git(project_dir, ["status", "--porcelain"])
    return len([l for l in result.stdout.splitlines() if l.strip()])


def _run_git(project_dir: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run git command in project directory."""
    try:
        return subprocess.run(
            ["git"] + args,
            cwd=str(project_dir),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return subprocess.CompletedProcess(
            args=["git"] + args, returncode=1, stdout="", stderr="git command failed",
        )
