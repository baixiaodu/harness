"""Pydantic v2 models for all Ralph JSON state files.

Every model uses model_validate_json() for safe reads (raises ValidationError
on corruption) and model_dump_json() for writes (proper string escaping).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Atomic I/O helpers
# ---------------------------------------------------------------------------


def atomic_write_json(path: Path, data: dict[str, Any] | str, *, indent: int = 2) -> None:
    """Atomic JSON write: write to .tmp, then rename. Cleans up .tmp on failure."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        text = data if isinstance(data, str) else json.dumps(data, indent=indent, ensure_ascii=False)
        tmp.write_text(text + "\n", encoding="utf-8")
        tmp.rename(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


class AtomicModel(BaseModel):
    """Base model with atomic file I/O for JSON state files."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    @classmethod
    def from_file(cls, path: Path) -> "AtomicModel":
        """Load and validate from a JSON file. Raises ValidationError on corruption."""
        text = path.read_text(encoding="utf-8")
        return cls.model_validate_json(text)

    def to_file(self, path: Path) -> None:
        """Atomic write: write to .tmp, then rename. Cleans up .tmp on failure."""
        atomic_write_json(path, self.model_dump_json(indent=2, by_alias=True))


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
    consecutive_api_errors: int = 0
    pause_cycles: int = 0
    timeout_durations: list[int] = Field(
        validation_alias="timeoutDurations", serialization_alias="timeoutDurations",
        default_factory=list,
    )
    idle_durations: list[int] = Field(
        validation_alias="idleDurations", serialization_alias="idleDurations",
        default_factory=list,
    )


class TimeoutResolution(BaseModel):
    """Result of timeout calculation for a story."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    timeout_seconds: int = 900
    reason: str = "default"
    original_timeout: int = 900
    complexity_score: float = 0.0


class EntropyTrend(BaseModel):
    """Trend analysis result for entropy direction."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    direction: Literal["converging", "stable", "diverging"] = "stable"
    confidence: float = 0.0


class MemoryPrediction(BaseModel):
    """Predicted memory trend from recent readings."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    trend: Literal["rising", "stable", "falling"] = "stable"
    mb_per_min: float = 0.0
    minutes_to_threshold: float = 9999.0
    current_free_mb: int = 0


class StoryRisk(BaseModel):
    """Risk assessment for a story based on history."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    risk_level: Literal["low", "medium", "high"] = "low"
    factors: list[str] = Field(default_factory=list)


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
    started_at: datetime | None = Field(validation_alias="startedAt", serialization_alias="startedAt", default=None)
    tool: str = ""
    tmux_session: str = Field(validation_alias="tmuxSession", serialization_alias="tmuxSession", default="")
    max_iterations: int = Field(validation_alias="maxIterations", serialization_alias="maxIterations", default=0)
    current_iteration: int = Field(validation_alias="currentIteration", serialization_alias="currentIteration", default=0)
    last_iteration_end: datetime | None = Field(validation_alias="lastIterationEnd", serialization_alias="lastIterationEnd", default=None)
    last_exit_code: int = Field(validation_alias="lastExitCode", serialization_alias="lastExitCode", default=0)
    status: Literal[
        "running",
        "complete",
        "recovering",
        "stopped_max_iterations",
        "stopped_all_skipped",
        "stopped_empty_run",
        "stopped_memory_starvation",
        "stopped_death_loop",
        "unrecoverable",
        "timed_out",
        "crashed",
        "stopped",
        "stopped_graceful",
        "paused_by_user",
        "needs_review",
        "ready",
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
    timestamp: datetime | None = Field(default=None)
    diagnosis: str = ""
    recovery_action: str = Field(validation_alias="recoveryAction", serialization_alias="recoveryAction", default="pending")


class HeartbeatInfo(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    last_write: datetime | None = Field(validation_alias="lastWrite", serialization_alias="lastWrite", default=None)
    stale_threshold_seconds: int = Field(validation_alias="staleThresholdSeconds", serialization_alias="staleThresholdSeconds", default=600)


class SnapshotEntry(BaseModel):
    """A git stash snapshot captured before a crash/timeout."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    stash_id: str = Field(validation_alias="stashId", serialization_alias="stashId", default="")
    story_id: str = Field(validation_alias="storyId", serialization_alias="storyId", default="")
    message: str = ""
    captured_at: datetime | None = Field(validation_alias="capturedAt", serialization_alias="capturedAt", default=None)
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


class SessionState(AtomicModel):
    """Central state file — session-state.json."""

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
    story_attempts: dict[str, int] = Field(validation_alias="storyAttempts", serialization_alias="storyAttempts", default_factory=dict)

    @field_validator("completed_stories", mode="before")
    @classmethod
    def _normalize_completed_stories(cls, v: Any) -> Any:
        """Auto-upgrade plain strings (corrupted state) to CompletedStory objects."""
        if not isinstance(v, list):
            return v
        result: list[dict[str, Any]] = []
        for item in v:
            if isinstance(item, str):
                result.append({"id": item})
            elif isinstance(item, dict):
                result.append(item)
            else:
                result.append(item)
        return result


# ---------------------------------------------------------------------------
# failure-snapshot.json
# ---------------------------------------------------------------------------


class FailureSnapshot(AtomicModel):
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


# ---------------------------------------------------------------------------
# recovery-config.json
# ---------------------------------------------------------------------------


class RecoveryRecord(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    story_id: str = Field(validation_alias="storyId", serialization_alias="storyId", default="")
    action: str = ""
    output: str = ""
    timestamp: datetime | None = Field(default=None)
    attempt_number: int = Field(validation_alias="attemptNumber", serialization_alias="attemptNumber", default=0)


class ResumeBackoff(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    consecutive_resumes: int = Field(validation_alias="consecutiveResumes", serialization_alias="consecutiveResumes", default=0)
    last_resume_at: datetime | None = Field(validation_alias="lastResumeAt", serialization_alias="lastResumeAt", default=None)
    next_allowed_at: datetime = Field(validation_alias="nextAllowedAt", serialization_alias="nextAllowedAt", default=None)  # type: ignore[assignment]
    max_consecutive_resumes: int = Field(validation_alias="maxConsecutiveResumes", serialization_alias="maxConsecutiveResumes", default=5)


class RecoveryOutcome(BaseModel):
    """Tracks whether a specific recovery action resolved failures."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    applied: int = 0
    resolved: int = 0
    wasted: int = 0


class RecoveryConfig(AtomicModel):
    version: Literal[1] = 1
    project: str = ""
    story_timeout_overrides: dict[str, int] = Field(validation_alias="storyTimeoutOverrides", serialization_alias="storyTimeoutOverrides", default_factory=dict)
    global_timeout_multiplier: float = Field(validation_alias="globalTimeoutMultiplier", serialization_alias="globalTimeoutMultiplier", default=1.0)
    total_recovery_count: int = Field(validation_alias="totalRecoveryCount", serialization_alias="totalRecoveryCount", default=0)
    last_recovery: RecoveryRecord | None = Field(validation_alias="lastRecovery", serialization_alias="lastRecovery", default=None)
    resume_backoff: ResumeBackoff | None = Field(validation_alias="resumeBackoff", serialization_alias="resumeBackoff", default=None)
    timeout_override_counts: dict[str, int] = Field(validation_alias="timeoutOverrideCounts", serialization_alias="timeoutOverrideCounts", default_factory=dict)
    recovery_outcomes: dict[str, RecoveryOutcome] = Field(
        validation_alias="recoveryOutcomes", serialization_alias="recoveryOutcomes",
        default_factory=dict,
    )


# ---------------------------------------------------------------------------
# constraints.yaml
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Adaptive phase planning models (manifest.json v2)
# ---------------------------------------------------------------------------


class StoryComplexity(str, Enum):
    XS = "XS"
    S = "S"
    M = "M"
    L = "L"
    XL = "XL"


COMPLEXITY_SCORE: dict[str, float] = {
    "XS": 0.25,
    "S": 0.5,
    "M": 1.0,
    "L": 2.0,
    "XL": 4.0,
}


class StoryType(str, Enum):
    backend = "backend"
    frontend = "frontend"
    integration = "integration"
    test = "test"
    config = "config"
    docs = "docs"
    infra = "infra"


class PlannedStory(BaseModel):
    """A story with planning metadata for manifest.json v2."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str
    title: str = ""
    type: StoryType = StoryType.backend
    complexity: StoryComplexity = StoryComplexity.M
    complexity_score: float = Field(
        validation_alias="complexityScore", serialization_alias="complexityScore", default=1.0
    )
    depends_on: list[str] = Field(
        validation_alias="dependsOn", serialization_alias="dependsOn", default_factory=list
    )
    acceptance_criteria: list[str] = Field(
        validation_alias="acceptanceCriteria", serialization_alias="acceptanceCriteria",
        default_factory=list,
    )
    description: str = ""

    def __init__(self, **data):
        super().__init__(**data)
        if "complexity_score" not in data and "complexityScore" not in data:
            self.complexity_score = COMPLEXITY_SCORE.get(
                data.get("complexity", "M"), 1.0
            )


class ManifestPhase(BaseModel):
    """A phase entry in manifest.json v2."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    number: int
    title: str = ""
    plan_file: str = Field(validation_alias="planFile", serialization_alias="planFile", default="")
    tasks: list[str] = Field(default_factory=list)
    branch_name: str = Field(validation_alias="branchName", serialization_alias="branchName", default="")
    description: str = ""
    complexity_budget_used: float = Field(
        validation_alias="complexityBudgetUsed", serialization_alias="complexityBudgetUsed", default=0.0
    )
    dependency_layer: int = Field(
        validation_alias="dependencyLayer", serialization_alias="dependencyLayer", default=0
    )


class AdaptiveManifest(BaseModel):
    """Manifest v2 with adaptive phase planning metadata."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    version: Literal[2] = 2
    project: str = ""
    total_phases: int = Field(validation_alias="totalPhases", serialization_alias="totalPhases", default=0)
    phases: list[ManifestPhase] = Field(default_factory=list)
    stories: list[PlannedStory] = Field(default_factory=list)
    dependency_graph: dict[str, list[str]] = Field(
        validation_alias="dependencyGraph", serialization_alias="dependencyGraph",
        default_factory=dict,
    )
    complexity_budget_per_phase: float = Field(
        validation_alias="complexityBudgetPerPhase", serialization_alias="complexityBudgetPerPhase",
        default=20.0,
    )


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
    hit_count: int = Field(default=0, validation_alias="hitCount", serialization_alias="hitCount")
    last_hit: str = Field(default="", validation_alias="lastHit", serialization_alias="lastHit")
    decay_status: Literal["active", "decayed", "stale"] = Field(
        default="active", validation_alias="decayStatus", serialization_alias="decayStatus",
    )


class AuditRule(BaseModel):
    """Runtime audit rule for tool_audit.py deny-list or output validation."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str
    pattern: str
    reason: str
    severity: Literal["block", "warn"] = "warn"
    target: Literal["tool", "output"] = "tool"


class LayerRule(BaseModel):
    """A single architectural layer boundary rule."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    from_pattern: str = Field(validation_alias="from", serialization_alias="from", default="")
    to_patterns: list[str] = Field(validation_alias="to", serialization_alias="to", default_factory=list)
    description: str = ""


class LayerViolation(BaseModel):
    """A single layer violation found during checking."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    file: str = ""
    layer: str = ""
    forbidden_import: str = ""
    import_resolves_to: str = ""
    rule_description: str = ""


class LayerCheckResult(BaseModel):
    """Result of layer compliance check."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    clean: bool = True
    violations: list[LayerViolation] = Field(default_factory=list)
    summary: str = ""


class QualityCheckResult(BaseModel):
    """Result of independent quality gate verification."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    passed: bool = True
    checks: dict[str, bool] = {}
    output: dict[str, str] = {}
    summary: str = ""


class SessionEntropyState(AtomicModel):
    """Cross-story entropy state persisted across the entire session."""

    version: Literal[1] = 1
    total_timeouts: int = Field(
        validation_alias="totalTimeouts", serialization_alias="totalTimeouts", default=0)
    total_crashes: int = Field(
        validation_alias="totalCrashes", serialization_alias="totalCrashes", default=0)
    avg_memory_free_mb: float = Field(
        validation_alias="avgMemoryFreeMb", serialization_alias="avgMemoryFreeMb", default=4096.0)
    memory_readings: list[int] = Field(
        validation_alias="memoryReadings", serialization_alias="memoryReadings",
        default_factory=list)
    project_health: float = Field(
        validation_alias="projectHealth", serialization_alias="projectHealth", default=1.0)
    iterations_tracked: int = Field(
        validation_alias="iterationsTracked", serialization_alias="iterationsTracked", default=0)


class ConstraintsConfig(AtomicModel):
    """Root model for constraints.yaml — YAML format, overrides JSON I/O."""

    version: Literal[1] = 1
    constraints: list[ConstraintEntry] = Field(default_factory=list)
    audit_rules: list[AuditRule] = Field(default_factory=list)
    dependencies: dict[str, Any] = Field(default_factory=dict)
    layer_rules: list[LayerRule] = Field(default_factory=list)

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


class OverseerStatus(AtomicModel):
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
