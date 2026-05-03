"""Worktree extension: creates a git worktree for isolated iteration.

Activation:

    export RALPH_WORKTREE=1

Behavior:
- setup(): creates a git worktree at <project_dir>/.ralph-worktrees/<slug>
- resolve_dir(): returns the worktree path (host-relative or container-relative)
- teardown(): removes the worktree via `git worktree remove --force`

When RALPH_WORKTREE is not set (or empty), the extension is inert — it
does not register and the noop default stays in place.

## State persistence

Because each IPC call to cli.py runs in a short-lived subprocess, the
worktree path is persisted to `<project_dir>/.ralph-worktrees/.active`
after setup(). resolve_dir() reads this file so it works across
separate IPC invocations. teardown() deletes the file.

## Docker composition

When both docker-bridge and worktree are active, the worktree path
inside the container differs from the host path. Set
RALPH_WORKTREE_CONTAINER_PATH to the container-relative workdir prefix
(e.g. "/home/sandbox/workspace") or leave it unset to auto-derive from
RALPH_SANDBOX_WORKDIR. The resolve_dir() return value is the
*container-relative* path when docker-bridge is active, so that
ralph-runner.sh can replace the `-w` flag in the docker command.

## Stale worktree pruning

On setup(), any worktree under .ralph-worktrees/ whose git reference
no longer resolves is pruned automatically. This handles orphaned
worktrees from crashed sessions.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Final

from lib.plugin_api import IterationContext, PluginAPI

_WORKTREES_DIR: Final[str] = ".ralph-worktrees"
_ACTIVE_MARKER: Final[str] = ".active"


class WorktreeProvider:
    name = "worktree"

    def __init__(self, project_dir: Path, container_prefix: str | None = None) -> None:
        self._project_dir = project_dir
        self._worktree_dir: Path | None = None
        self._container_prefix = container_prefix

    def resolve_dir(self, ctx: IterationContext) -> Path | None:
        worktree_dir = self._worktree_dir or self._read_active(ctx.project_dir)
        if worktree_dir is None:
            return None
        if self._container_prefix is not None:
            rel = worktree_dir.relative_to(self._project_dir)
            return Path(self._container_prefix) / rel
        return worktree_dir

    def setup(self, ctx: IterationContext) -> None:
        self._prune_stale(ctx.project_dir)
        slug = f"{int(time.time())}-{ctx.story_id or 'session'}"
        wt_dir = ctx.project_dir / _WORKTREES_DIR / slug
        wt_dir.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(
                ["git", "worktree", "add", str(wt_dir), "HEAD", "--detach"],
                cwd=str(ctx.project_dir),
                capture_output=True,
                text=True,
                check=True,
            )
            self._worktree_dir = wt_dir
            # Persist for cross-IPC resolve_dir
            (ctx.project_dir / _WORKTREES_DIR / _ACTIVE_MARKER).write_text(
                str(wt_dir), encoding="utf-8"
            )
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                f"worktree setup failed: {exc.stderr.strip()}" if exc.stderr else str(exc)
            ) from exc

    def teardown(self, ctx: IterationContext) -> None:
        worktree_dir = self._worktree_dir or self._read_active(ctx.project_dir)
        if worktree_dir is not None:
            try:
                subprocess.run(
                    ["git", "worktree", "remove", str(worktree_dir), "--force"],
                    cwd=str(ctx.project_dir),
                    capture_output=True,
                    text=True,
                    check=True,
                )
            except subprocess.CalledProcessError:
                pass
        self._worktree_dir = None
        marker = ctx.project_dir / _WORKTREES_DIR / _ACTIVE_MARKER
        if marker.exists():
            marker.unlink()

    def _read_active(self, project_dir: Path) -> Path | None:
        marker = project_dir / _WORKTREES_DIR / _ACTIVE_MARKER
        if not marker.exists():
            return None
        try:
            path_str = marker.read_text(encoding="utf-8").strip()
            if path_str:
                return Path(path_str)
        except OSError:
            pass
        return None

    @staticmethod
    def _prune_stale(project_dir: Path) -> None:
        wt_root = project_dir / _WORKTREES_DIR
        if not wt_root.is_dir():
            return
        for entry in wt_root.iterdir():
            if not entry.is_dir():
                continue
            try:
                result = subprocess.run(
                    ["git", "worktree", "list", "--porcelain"],
                    cwd=str(project_dir),
                    capture_output=True,
                    text=True,
                    check=True,
                )
                if str(entry) not in result.stdout:
                    import shutil
                    shutil.rmtree(entry, ignore_errors=True)
            except subprocess.CalledProcessError:
                pass
        subprocess.run(
            ["git", "worktree", "prune"],
            cwd=str(project_dir),
            capture_output=True,
            text=True,
        )


def register(api: PluginAPI) -> None:
    flag = os.environ.get("RALPH_WORKTREE", "").strip()
    if not flag or flag in ("0", "false", "no"):
        return

    project_dir_str = os.environ.get("PROJECT_DIR", "").strip()
    if not project_dir_str:
        api.notify("worktree: PROJECT_DIR not set — cannot create worktree", level="warn")
        return
    project_dir = Path(project_dir_str)

    # Determine container path prefix for docker composition
    container_prefix: str | None = None
    explicit = os.environ.get("RALPH_WORKTREE_CONTAINER_PATH", "").strip()
    if explicit:
        container_prefix = explicit
    else:
        sandbox_workdir = os.environ.get("RALPH_SANDBOX_WORKDIR", "").strip()
        if sandbox_workdir:
            container_prefix = sandbox_workdir

    provider = WorktreeProvider(project_dir, container_prefix)
    api.register_directory(provider)
    api.notify(
        f"worktree: directory isolation enabled (project={project_dir}"
        f"{f', container_prefix={container_prefix}' if container_prefix else ''})"
    )
