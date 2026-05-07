"""Cross-story entropy conduction — carry systemic issues across story boundaries.

Persists a SessionEntropyState that tracks project-wide health across the
entire session, independent of per-story counters.

Env-var: RALPH_ENTROPY_CONDUCTION=true (default: enabled).
"""

from __future__ import annotations

import os
from pathlib import Path

from .schemas import SessionEntropyState


ENTROPY_FILE = "entropy-state.json"


def _entropy_path(runtime_dir: Path) -> Path:
    return runtime_dir / "diagnostics" / ENTROPY_FILE


def init_entropy_state(runtime_dir: Path) -> SessionEntropyState:
    """Initialize or load entropy state for this session."""
    path = _entropy_path(runtime_dir)
    if path.exists():
        try:
            return SessionEntropyState.from_file(path)
        except Exception:
            pass
    state = SessionEntropyState()
    state.to_file(path)
    return state


def update_entropy_on_iteration(
    state: SessionEntropyState,
    exit_code: int,
    duration: int,
    memory_mb: int,
) -> SessionEntropyState:
    """Update entropy state after each iteration."""
    state.iterations_tracked += 1

    if exit_code == 124:
        state.total_timeouts += 1
    elif exit_code != 0:
        state.total_crashes += 1

    if memory_mb > 0:
        state.memory_readings = list(state.memory_readings[-19:]) + [memory_mb]
        state.avg_memory_free_mb = sum(state.memory_readings) / len(state.memory_readings)

    health = 1.0
    if state.iterations_tracked > 0:
        failure_rate = (state.total_timeouts + state.total_crashes) / state.iterations_tracked
        health -= failure_rate * 0.5
    if state.avg_memory_free_mb < 500:
        health -= 0.2
    if state.avg_memory_free_mb < 200:
        health -= 0.3
    state.project_health = max(0.0, min(1.0, health))

    return state


def should_throttle(state: SessionEntropyState) -> bool:
    """Return True if project health is critically low."""
    return state.project_health < 0.3


def entropy_adjusted_budget(
    max_iterations: int,
    pending_stories: int,
    state: SessionEntropyState,
) -> int:
    """Adjust per-story iteration budget based on entropy state."""
    if os.environ.get("RALPH_ENTROPY_CONDUCTION", "true").lower() in ("false", "0", "no"):
        return max_iterations

    if should_throttle(state):
        return max(max_iterations // 2, 2)

    if state.project_health < 0.6:
        return max(int(max_iterations * 0.75), 2)

    return max_iterations


def save_entropy_state(state: SessionEntropyState, runtime_dir: Path) -> None:
    """Persist entropy state."""
    path = _entropy_path(runtime_dir)
    state.to_file(path)
