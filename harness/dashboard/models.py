"""Dashboard data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StorySummary:
    id: str
    title: str
    passes: bool
    skipped: bool = False
    duration_seconds: int = 0
    attempts: int = 0
    phase: int = 0


@dataclass
class ProjectState:
    project: str
    status: str
    current_story: dict[str, Any] = field(default_factory=dict)
    pending_stories: list[str] = field(default_factory=list)
    completed_stories: list[dict[str, Any]] = field(default_factory=list)
    failure_history: list[dict[str, Any]] = field(default_factory=list)
    stories: list[StorySummary] = field(default_factory=list)
    phase: dict[str, Any] = field(default_factory=dict)
    overseer: dict[str, Any] = field(default_factory=dict)
    progress: str = ""
    diagnostics: list[dict[str, str]] = field(default_factory=list)
    logs: list[dict[str, str]] = field(default_factory=list)
    run_mode: str = "single"
    paused: bool = False
    approval_pending: dict[str, Any] = field(default_factory=dict)
