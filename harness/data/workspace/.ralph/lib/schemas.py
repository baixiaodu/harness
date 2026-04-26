"""Pydantic v2 models for all Ralph JSON state files.

Every model uses model_validate_json() for safe reads (raises ValidationError
on corruption) and model_dump_json() for writes (proper string escaping).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Shared nested models
# ---------------------------------------------------------------------------


class DiagnosisEntry(BaseModel):
    """Describes a failure's classification and details."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    category: str
    details: str


# ---------------------------------------------------------------------------
# preflight results
# ---------------------------------------------------------------------------


class PreflightCheck(BaseModel):
    """Individual pre-flight check result."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    name: str
    status: Literal["pass", "warn", "fail"]
    detail: str = ""
    value: str | None = None


class PreflightResult(BaseModel):
    """Result of pre-flight validation suite."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    ok: bool
    checks: list[PreflightCheck] = Field(default_factory=list)
    project_dir: str = ""
    project_name: str = ""


# ---------------------------------------------------------------------------
# iteration models
# ---------------------------------------------------------------------------


class CounterState(BaseModel):
    """Track consecutive failure/idle counters across iterations."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    consecutive_timeouts: int = 0
    consecutive_idle: int = 0
    consecutive_no_changes: int = 0
    consecutive_identical_error: int = 0
    pause_cycles: int = 0


class TimeoutResolution(BaseModel):
    """Result of timeout calculation for a story."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    timeout_seconds: int = 900
    reason: str = "default"
    original_timeout: int = 900


class StoryCompletionResult(BaseModel):
    """Result of story completion detection."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    newly_completed: list[str] = Field(default_factory=list)
    has_new_completions: bool = False
    before_completed_ids: list[str] = Field(default_factory=list)
    after_completed_ids: list[str] = Field(default_factory=list)


class DeathLoopCheck(BaseModel):
    """Result of death-loop detection."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    is_death_loop: bool = False
    error_signature: str = ""
    consecutive_identical: int = 0
    max_allowed: int = 3


class PauseCheckResult(BaseModel):
    """Result of memory-pressure pause check."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    should_pause: bool = False
    should_halt: bool = False
    reason: str = ""
    free_mb: int = 0
    pause_cycles: int = 0
    max_pause_cycles: int = 10


# ---------------------------------------------------------------------------
# session-state.json
# ---------------------------------------------------------------------------


class SessionInfo(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str = ""
    started_at: datetime = Field(validation_alias="startedAt", serialization_alias="startedAt", default=None)  # type: ignore[assignment]
    tool: str = ""
    tmux_session: str = Field(validation_alias="tmuxSession", serialization_alias="tmuxSession", default="")
    max_iterations: int = Field(validation_alias="maxIterations", serialization_alias="maxIterations", default=0)
    current_iteration: int = Field(validation_alias="currentIteration", serialization_alias="currentIteration", default=0)
    last_iteration_end: datetime = Field(validation_alias="lastIterationEnd", serialization_alias="lastIterationEnd", default=None)  # type: ignore[assignment]
    last_exit_code: int = Field(validation_alias="lastExitCode", serialization_alias="lastExitCode", default=0)
    status: Literal[
        "running",
        "complete",
        "recovering",
        "stopped_max_iterations",
        "stopped_all_skipped",
        "stopped_empty_run",
        "unrecoverable",
        "timed_out",
        "crashed",
        "stopped",
        "needs_review",
    ] = "running"


class CurrentStory(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str = ""
    title: str = ""
    attempt_number: int = Field(validation_alias="attemptNumber", serialization_alias="attemptNumber", default=0)
    started_at: datetime | None = Field(validation_alias="startedAt", serialization_alias="startedAt", default=None)
    timeout_seconds: int = Field(validation_alias="timeoutSeconds", serialization_alias="timeoutSeconds", default=0)


class CompletedStory(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str = ""
    completed_at: datetime | None = Field(validation_alias="completedAt", serialization_alias="completedAt", default=None)
    exit_code: int = Field(validation_alias="exitCode", serialization_alias="exitCode", default=0)
    duration_seconds: int = Field(validation_alias="durationSeconds", serialization_alias="durationSeconds", default=0)


class FailureEntry(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    story_id: str = Field(validation_alias="storyId", serialization_alias="storyId", default="")
    attempt_number: int = Field(validation_alias="attemptNumber", serialization_alias="attemptNumber", default=0)
    exit_code: int = Field(validation_alias="exitCode", serialization_alias="exitCode", default=0)
    failure_type: str = Field(validation_alias="failureType", serialization_alias="failureType", default="unknown")
    timestamp: datetime = Field(default=None)  # type: ignore[assignment]
    diagnosis: str = ""
    recovery_action: str = Field(validation_alias="recoveryAction", serialization_alias="recoveryAction", default="pending")


class HeartbeatInfo(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    last_write: datetime = Field(validation_alias="lastWrite", serialization_alias="lastWrite", default=None)  # type: ignore[assignment]
    stale_threshold_seconds: int = Field(validation_alias="staleThresholdSeconds", serialization_alias="staleThresholdSeconds", default=600)


class SnapshotEntry(BaseModel):
    """A git stash snapshot captured before a crash/timeout."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    stash_id: str = Field(validation_alias="stashId", serialization_alias="stashId", default="")
    story_id: str = Field(validation_alias="storyId", serialization_alias="storyId", default="")
    message: str = ""
    captured_at: datetime = Field(validation_alias="capturedAt", serialization_alias="capturedAt", default=None)  # type: ignore[assignment]
    files: list[str] = Field(default_factory=list)


class RecoveryContext(BaseModel):
    """Captures recovery.snapshots[] in session-state.json."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    snapshots: list[SnapshotEntry] = Field(default_factory=list)


class PhaseInfo(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    current: int = 0
    total: int = 0
    title: str = ""


class HandoffEntry(BaseModel):
    """Records an agent handoff event."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    from_agent: str = Field(validation_alias="fromAgent", serialization_alias="fromAgent", default="")
    to_agent: str = Field(validation_alias="toAgent", serialization_alias="toAgent", default="")
    reason: str = ""
    timestamp: datetime = Field(default=None)  # type: ignore[assignment]


class SessionState(BaseModel):
    """Central state file — session-state.json."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    version: Literal[1] = 1
    project: str = ""
    project_dir: str = Field(validation_alias="projectDir", serialization_alias="projectDir", default="")
    session: SessionInfo
    current_story: CurrentStory = Field(validation_alias="currentStory", serialization_alias="currentStory", default_factory=CurrentStory)
    pending_stories: list[str] = Field(validation_alias="pendingStories", serialization_alias="pendingStories", default_factory=list)
    completed_stories: list[CompletedStory] = Field(validation_alias="completedStories", serialization_alias="completedStories", default_factory=list)
    failure_history: list[FailureEntry] = Field(validation_alias="failureHistory", serialization_alias="failureHistory", default_factory=list)
    heart_beat: HeartbeatInfo = Field(validation_alias="heartBeat", serialization_alias="heartBeat", default_factory=lambda: HeartbeatInfo())
    phase: PhaseInfo | None = None
    recovery: RecoveryContext | None = None
    skipped_stories: list[str] = Field(validation_alias="skippedStories", serialization_alias="skippedStories", default_factory=list)
    current_agent: str = Field(validation_alias="currentAgent", serialization_alias="currentAgent", default="coding")
    handoff_history: list[HandoffEntry] = Field(validation_alias="handoffHistory", serialization_alias="handoffHistory", default_factory=list)

    @classmethod
    def from_file(cls, path: Path) -> "SessionState":
        """Load and validate from a file path. Raises ValidationError on corruption."""
        text = path.read_text(encoding="utf-8")
        return cls.model_validate_json(text)

    def to_file(self, path: Path) -> None:
        """Atomic write: write to .tmp, then rename. Cleans up .tmp on failure."""
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_text(self.model_dump_json(indent=2, by_alias=True) + "\n", encoding="utf-8")
            tmp.rename(path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise


# ---------------------------------------------------------------------------
# failure-snapshot.json
# ---------------------------------------------------------------------------


class FailureSnapshot(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    version: Literal[1] = 1
    story_id: str = Field(validation_alias="storyId", serialization_alias="storyId", default="")
    story_title: str = Field(validation_alias="storyTitle", serialization_alias="storyTitle", default="")
    iteration: int = 0
    attempt_number: int = Field(validation_alias="attemptNumber", serialization_alias="attemptNumber", default=0)
    exit_code: int = Field(validation_alias="exitCode", serialization_alias="exitCode", default=0)
    failure_type: Literal[
        "timeout",
        "oom_kill",
        "abort",
        "crash",
        "missing_dependency",
        "disk_full",
        "idle_loop",
        "budget_exhausted",
        "unknown",
    ] = Field(validation_alias="failureType", serialization_alias="failureType", default="unknown")
    timeout_seconds: int = Field(validation_alias="timeoutSeconds", serialization_alias="timeoutSeconds", default=0)
    duration_seconds: int = Field(validation_alias="durationSeconds", serialization_alias="durationSeconds", default=0)
    timestamp: datetime = Field(default=None)  # type: ignore[assignment]
    last_output_lines: list[str] = Field(validation_alias="lastOutputLines", serialization_alias="lastOutputLines", default_factory=list)
    last_progress_entry: str = Field(validation_alias="lastProgressEntry", serialization_alias="lastProgressEntry", default="N/A")
    recovery_attempts: int = Field(validation_alias="recoveryAttempts", serialization_alias="recoveryAttempts", default=0)
    max_recovery_attempts: int = Field(validation_alias="maxRecoveryAttempts", serialization_alias="maxRecoveryAttempts", default=3)
    skipped: bool = False
    diagnosis: DiagnosisEntry

    @classmethod
    def from_file(cls, path: Path) -> "FailureSnapshot":
        text = path.read_text(encoding="utf-8")
        return cls.model_validate_json(text)

    def to_file(self, path: Path) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_text(self.model_dump_json(indent=2, by_alias=True) + "\n", encoding="utf-8")
            tmp.rename(path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise


# ---------------------------------------------------------------------------
# recovery-config.json
# ---------------------------------------------------------------------------


class RecoveryRecord(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    story_id: str = Field(validation_alias="storyId", serialization_alias="storyId", default="")
    action: str = ""
    output: str = ""
    timestamp: datetime = Field(default=None)  # type: ignore[assignment]
    attempt_number: int = Field(validation_alias="attemptNumber", serialization_alias="attemptNumber", default=0)


class ResumeBackoff(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    consecutive_resumes: int = Field(validation_alias="consecutiveResumes", serialization_alias="consecutiveResumes", default=0)
    last_resume_at: datetime = Field(validation_alias="lastResumeAt", serialization_alias="lastResumeAt", default=None)  # type: ignore[assignment]
    next_allowed_at: datetime = Field(validation_alias="nextAllowedAt", serialization_alias="nextAllowedAt", default=None)  # type: ignore[assignment]
    max_consecutive_resumes: int = Field(validation_alias="maxConsecutiveResumes", serialization_alias="maxConsecutiveResumes", default=5)


class RecoveryConfig(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    version: Literal[1] = 1
    project: str = ""
    story_timeout_overrides: dict[str, int] = Field(validation_alias="storyTimeoutOverrides", serialization_alias="storyTimeoutOverrides", default_factory=dict)
    global_timeout_multiplier: float = Field(validation_alias="globalTimeoutMultiplier", serialization_alias="globalTimeoutMultiplier", default=1.0)
    total_recovery_count: int = Field(validation_alias="totalRecoveryCount", serialization_alias="totalRecoveryCount", default=0)
    last_recovery: RecoveryRecord | None = Field(validation_alias="lastRecovery", serialization_alias="lastRecovery", default=None)
    resume_backoff: ResumeBackoff | None = Field(validation_alias="resumeBackoff", serialization_alias="resumeBackoff", default=None)

    @classmethod
    def from_file(cls, path: Path) -> "RecoveryConfig":
        text = path.read_text(encoding="utf-8")
        return cls.model_validate_json(text)

    def to_file(self, path: Path) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_text(self.model_dump_json(indent=2, by_alias=True) + "\n", encoding="utf-8")
            tmp.rename(path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise


# ---------------------------------------------------------------------------
# constraints.yaml
# ---------------------------------------------------------------------------


class ConstraintEntry(BaseModel):
    """A single (forbidden, required) behavioral constraint pair."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str
    domain: str = ""
    name: str = ""
    forbidden: str
    required: str
    severity: Literal["block", "warn", "info"] = "warn"
    critical: bool = False
    agents: list[str] = Field(default_factory=list)
    audit: dict[str, Any] | None = None


class AuditRule(BaseModel):
    """Runtime audit rule for tool_audit.py deny-list or output validation."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str
    pattern: str
    reason: str
    severity: Literal["block", "warn"] = "warn"
    target: Literal["tool", "output"] = "tool"


class ConstraintsConfig(BaseModel):
    """Root model for constraints.yaml."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    version: Literal[1] = 1
    constraints: list[ConstraintEntry] = Field(default_factory=list)
    audit_rules: list[AuditRule] = Field(default_factory=list)

    @classmethod
    def from_file(cls, path: Path) -> "ConstraintsConfig":
        """Load and validate from a YAML file path."""
        import yaml

        text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
        return cls.model_validate(data)

    def to_file(self, path: Path) -> None:
        """Atomic write: write to .tmp, then rename."""
        import yaml

        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_text(
                yaml.safe_dump(
                    self.model_dump(by_alias=True),
                    default_flow_style=False,
                    sort_keys=False,
                    allow_unicode=True,
                ),
                encoding="utf-8",
            )
            tmp.rename(path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise


# ---------------------------------------------------------------------------
# overseer-status.json
# ---------------------------------------------------------------------------


class AlertEntry(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    type: str
    target: str
    detail: str = ""
    value: str = ""
    suggested_action: str = Field(default="", validation_alias="suggestedAction", serialization_alias="suggestedAction")
    at: datetime = Field(default=None)  # type: ignore[assignment]


class ActionRecord(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    type: str
    target: str
    detail: str
    at: datetime = Field(default=None)  # type: ignore[assignment]


class OverseerStatus(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    version: Literal[1] = 1
    project: str = ""
    started_at: datetime = Field(validation_alias="startedAt", serialization_alias="startedAt", default=None)  # type: ignore[assignment]
    auto_heal: bool = Field(validation_alias="autoHeal", serialization_alias="autoHeal", default=False)
    alerts: list[AlertEntry] = Field(default_factory=list)
    actions: list[ActionRecord] = Field(default_factory=list)
    health: Literal["healthy", "degraded", "critical", "unknown"] = "unknown"
    spin_count: int = Field(validation_alias="spinCount", serialization_alias="spinCount", default=0)
    last_check: datetime | None = Field(validation_alias="lastCheck", serialization_alias="lastCheck", default=None)
    memory_free_mb: int | None = Field(validation_alias="memoryFreeMB", serialization_alias="memoryFreeMB", default=None)
    tiny_output_count: int = Field(validation_alias="tinyOutputCount", serialization_alias="tinyOutputCount", default=0)

    @classmethod
    def from_file(cls, path: Path) -> "OverseerStatus":
        text = path.read_text(encoding="utf-8")
        return cls.model_validate_json(text)

    def to_file(self, path: Path) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_text(self.model_dump_json(indent=2, by_alias=True) + "\n", encoding="utf-8")
            tmp.rename(path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
