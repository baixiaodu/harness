"""Detect concurrent ralph-spawned claude processes.

The bash concurrency gate (ralph.sh + ralph-loop-handlers.sh) calls this
module via lib/cli.py to decide whether to skip an iteration. The tight
cmdline pattern matches ONLY ralph-runner-spawned claudes, so the user's
own Claude Code terminal sessions are not counted.
"""

from __future__ import annotations

import os
import subprocess
from typing import Callable, Optional

RALPH_CLAUDE_PATTERN = "claude --dangerously-skip-permissions --no-session-persistence"
DEFAULT_THRESHOLD = 4
ENV_OVERRIDE = "RALPH_MAX_CONCURRENT_CLAUDE"


def _pgrep(pattern: str) -> list[int]:
    """Return PIDs whose cmdline contains `pattern`.

    Returns [] on any subprocess error so callers can fail open.
    """
    try:
        out = subprocess.run(
            ["pgrep", "-f", pattern],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    return [int(x) for x in out.stdout.split() if x.strip().isdigit()]


def _resolve_threshold(env: Optional[dict] = None) -> int:
    env = env if env is not None else os.environ
    raw = (env.get(ENV_OVERRIDE) or "").strip()
    if raw.isdigit() and int(raw) >= 1:
        return int(raw)
    return DEFAULT_THRESHOLD


def detect(
    self_pid: Optional[int] = None,
    pgrep_fn: Callable[[str], list[int]] = _pgrep,
    env: Optional[dict] = None,
) -> dict:
    """Detect ralph-spawned claude processes, excluding ``self_pid``.

    Returns a dict with keys ``count``, ``pids``, ``threshold``, ``abort``.
    """
    pids = [p for p in pgrep_fn(RALPH_CLAUDE_PATTERN) if p != self_pid]
    threshold = _resolve_threshold(env)
    return {
        "count": len(pids),
        "pids": sorted(pids),
        "threshold": threshold,
        "abort": len(pids) >= threshold,
    }
