"""CLI entry point — bridge between bash scripts and Python state library.

Usage:
    python3 cli.py <command> <path> [--input JSON_OR_-]

All commands read JSON from --input (or stdin if -), write JSON to stdout,
errors to stderr, exit 0 on success / non-zero on failure.

Exit codes:
    0 — success
    1 — input validation error (bad JSON, missing file)
    2 — state corruption (schema validation failed)
    3 — business logic error
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure parent directory is on the path so `from lib import ...` works
sys.path.insert(0, str(Path(__file__).parent.parent))

from lib import state as st
from lib.schemas import (
    FailureSnapshot,
    OverseerStatus,
    RecoveryConfig,
    SessionState,
)

CMD_MAP = {
    "load_state",
    "save_state",
    "init_state",
    "update_iteration",
    "record_failure",
    "record_story_complete",
    "mark_session_status",
    "set_phase",
    "reset_for_phase",
    "build_recovery_context",
    "snapshot_working_tree",
    "restore_working_tree",
    "get_timeout_override",
    "set_timeout_override",
    "load_failure",
    "load_recovery_config",
    "load_overseer_status",
    "handle_recovery",
    "classify_failure",
    "check_max_attempts",
    "overseer_detect_stuck_story",
    "overseer_detect_spinning",
    "overseer_detect_timeout_escalation",
    "overseer_detect_memory_pressure",
    "overseer_detect_phase_issue",
    "overseer_run_checks",
    "overseer_init_status",
    "overseer_update_status",
    "overseer_add_alert",
    "overseer_record_action",
    "overseer_auto_heal",
    "resolve_templates_dir",
    "resolve_runtime_dir",
    "detect_project_dir",
    "detect_project_name",
    "find_all_projects",
    "convert_plan_to_prd",
    "get_disk_free_mb",
    "get_memory_free_mb",
    "append_context",
    "build_context_injection",
    "audit_tools",
    "audit_output",
    "assemble_prompt",
    "detect_handoff",
    "apply_handoff",
    "get_current_agent",
    "load_constraints",
    "render_constraints",
    "get_audit_rules",
    "validate_constraints",
    "log_event",
    "workflow_validate_prd",
    "workflow_validate_session",
    "workflow_validate_story_order",
    # Pre-flight commands
    "preflight_run",
    "preflight_detect_project",
    "preflight_check_node_modules",
    "preflight_auto_populate",
    # Iteration commands
    "iteration_resolve_timeout",
    "iteration_detect_completions",
    "iteration_update_counter_success",
    "iteration_update_counter_timeout",
    "iteration_update_counter_idle",
    "iteration_check_death_loop",
    "iteration_check_pause",
    "iteration_check_post_recovery",
    # Git operation commands
    "git_auto_commit",
    "git_ensure_gitignore",
    "git_archive_branch_change",
    "git_archive_session",
    "git_check_no_changes",
    "git_head_hash",
    "git_has_changes",
    "git_ensure_main_branch",
    "git_checkout_branch",
    "git_create_feature_branch",
    "git_merge_feature_branch",
    "git_current_branch",
    # Phase management commands
    "signal_skip_story",
    "phase_ensure_us_final",
    "process_overseer_signal",
    "resolve_session_init",
    "phase_auto_split",
    "check_circuit_breaker",
    "check_resume_backoff",
    "update_resume_backoff",
    "resolve_resume_status",
    # Plugin pipeline
    "plugins_init",
    "plugins_event",
    "sandbox_setup",
    "sandbox_teardown",
    "plugins_workdir",
    # Tracing
    "trace_start",
    "trace_end",
    "trace_read",
    "trace_summary",
    # Story attempt tracking
    "increment_story_attempt",
    "get_story_attempt_count",
    # Viability gate
    "viability_check",
    # Experience crystallization
    "crystallize_experience",
    "crystallize_batch",
    # Layer guard
    "layer_check",
    # Quality gate
    "quality_check",
    # Recovery outcome tracking
    "recovery_record_outcome",
    "recovery_get_last_info",
    # Entropy trend
    "entropy_compute_trend",
    # Cross-story entropy
    "entropy_init",
    "entropy_update",
    "entropy_check",
    "entropy_adjusted_budget",
    # Constraint decay
    "constraint_record_hit",
    "constraint_decay",
    # Proactive prediction
    "overseer_predict_memory",
    "overseer_predict_story_risk",
    # Concurrency gate
    "check_concurrency",
    # PRD and manifest file operations
    "prd_set_story_pass",
    "prd_add_stories",
    "manifest_update_phase",
    # Adaptive phase generation
    "adaptive_compute_phases",
    "adaptive_analyze_plan",
    # Self-healing
    "self_heal_check",
    "self_heal_repair",
    # Lifecycle control
    "lifecycle_pause_user",
    "lifecycle_resume",
    "lifecycle_stop_graceful",
    "lifecycle_retry_story",
    "lifecycle_rollback_story",
    "lifecycle_reset",
    # Pre-story snapshots
    "snapshot_pre_story",
    "restore_pre_story",
    "discard_pre_story_snapshot",
    # Story retry counters
    "story_retry_get",
    "story_retry_increment",
    "story_retry_reset",
}

# ---------------------------------------------------------------------------
# Command registry (incremental migration from if-chain)
# ---------------------------------------------------------------------------

_HANDLERS: dict[str, object] = {}

_COMPAT_ALIASES: dict[str, str] = {
    "load_model": "load_state",
}


def register(name: str):
    """Decorator to register a command handler in the dispatch table."""
    def decorator(fn):
        _HANDLERS[name] = fn
        return fn
    return decorator


def _read_input(args: argparse.Namespace) -> dict:
    """Read input JSON from --input argument or stdin."""
    if args.input == "-":
        text = sys.stdin.read()
    elif args.input:
        text = args.input
    else:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        print(f"ERROR: invalid JSON input: {e}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ralph state library CLI")
    parser.add_argument("command", choices=sorted(CMD_MAP))
    parser.add_argument("path", nargs="?", default="", help="File or directory path")
    parser.add_argument("--input", "-i", default="", help="JSON string or - for stdin")

    args = parser.parse_args()

    path = Path(args.path) if args.path else None
    input_data = _read_input(args)

    try:
        result = _dispatch(args.command, path, input_data)
        if result is not None:
            if isinstance(result, dict) or isinstance(result, list):
                print(json.dumps(result, indent=2, default=str))
            else:
                print(result)
    except FileNotFoundError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        # Check for Pydantic ValidationError (state corruption)
        if "ValidationError" in type(e).__name__:
            print(f"ERROR: state corruption: {e}", file=sys.stderr)
            sys.exit(2)
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(3)


# ---------------------------------------------------------------------------
# Registered command handlers (incremental migration from if-chain)
# ---------------------------------------------------------------------------


@register("load_state")
def _cmd_load_state(path: Path | None, data: dict) -> object:
    s = SessionState.from_file(path)
    return json.loads(s.model_dump_json())


@register("save_state")
def _cmd_save_state(path: Path | None, data: dict) -> object:
    s = SessionState.model_validate(data)
    s.to_file(path)
    return {"ok": True}


@register("init_state")
def _cmd_init_state(path: Path | None, data: dict) -> object:
    phase_num = data.get("phase_num")
    total_phases = data.get("total_phases")
    return json.loads(
        st.init_state(
            path,
            data.get("project_name", ""),
            data.get("project_dir", ""),
            data.get("session_name", ""),
            data.get("tool", "claude"),
            data.get("max_iterations", 10),
            Path(data["prd_path"]) if data.get("prd_path") else None,
            phase_num=int(phase_num) if phase_num is not None else None,
            total_phases=int(total_phases) if total_phases is not None else None,
            phase_title=data.get("phase_title", ""),
        ).model_dump_json()
    )


@register("update_iteration")
def _cmd_update_iteration(path: Path | None, data: dict) -> object:
    return json.loads(
        st.update_iteration(
            path,
            data["iteration"],
            data["exit_code"],
            data["duration"],
            data["story_id"],
            data["story_title"],
            data.get("pending_ids", []),
            data.get("session_name", ""),
            data.get("timeout", 900),
        ).model_dump_json()
    )


@register("record_failure")
def _cmd_record_failure(path: Path | None, data: dict) -> object:
    snap, state = st.record_failure(
        path,
        Path(data["state_path"]),
        data["story_id"],
        data.get("story_title", ""),
        data.get("iteration", 0),
        data.get("exit_code", 0),
        data.get("timeout", 900),
        data.get("duration", 0),
        data.get("last_output_lines", []),
        data.get("last_progress_entry", "N/A"),
        Path(data["progress_path"]) if data.get("progress_path") else None,
        failure_type=data.get("failure_type") or None,
    )
    return {"snapshot": json.loads(snap.model_dump_json()), "state": json.loads(state.model_dump_json())}


@register("record_story_complete")
def _cmd_record_story_complete(path: Path | None, data: dict) -> object:
    return json.loads(
        st.record_story_complete(
            path, data.get("story_id", ""), data.get("exit_code", 0), data.get("duration", 0)
        ).model_dump_json()
    )


@register("mark_session_status")
def _cmd_mark_session_status(path: Path | None, data: dict) -> object:
    return json.loads(
        st.mark_session_status(path, data.get("status", "stopped")).model_dump_json()
    )


@register("load_failure")
def _cmd_load_failure(path: Path | None, data: dict) -> object:
    return json.loads(FailureSnapshot.from_file(path).model_dump_json())


@register("load_recovery_config")
def _cmd_load_recovery_config(path: Path | None, data: dict) -> object:
    return json.loads(RecoveryConfig.from_file(path).model_dump_json())


@register("load_overseer_status")
def _cmd_load_overseer_status(path: Path | None, data: dict) -> object:
    return json.loads(OverseerStatus.from_file(path).model_dump_json())


@register("get_timeout_override")
def _cmd_get_timeout_override(path: Path | None, data: dict) -> object:
    return st.get_timeout_override(path, data.get("story_id", ""))


@register("set_timeout_override")
def _cmd_set_timeout_override(path: Path | None, data: dict) -> object:
    return json.loads(
        st.set_timeout_override(path, data["story_id"], data["timeout"]).model_dump_json()
    )


@register("overseer_auto_heal")
def _cmd_overseer_auto_heal(path: Path | None, data: dict) -> object:
    from lib.overseer import run_auto_heal
    project_dir = Path(data.get("project_dir", str(path.parent)))
    ralph_dir = Path(data.get("ralph_dir", str(path.parent / ".ralph")))
    return json.loads(run_auto_heal(path, project_dir, ralph_dir).model_dump_json())


@register("self_heal_check")
def _cmd_self_heal_check(path: Path | None, data: dict) -> object:
    from lib.self_heal import self_heal_check
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    results = self_heal_check(runtime_dir)
    return {"healed": sum(1 for r in results if r.get("repaired")), "findings": results}


@register("self_heal_repair")
def _cmd_self_heal_repair(path: Path | None, data: dict) -> object:
    from lib.self_heal import self_heal_repair
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    problems = data.get("problems")
    return self_heal_repair(runtime_dir, problems)


@register("plugins_init")
def _cmd_plugins_init(path: Path | None, data: dict) -> object:
    """Discover plugins, fire session_start, return wrapper command vector.

    Input is the full IterationContext (project_dir, runtime_dir, ...).
    Output: {"wrapper": [...], "loaded": [...], "workdir": "...", "prompt_suffix": "...", "cancel": bool}
    """
    from lib.plugin_api import IterationContext
    from lib.plugin_loader import load_plugins

    ctx = IterationContext.from_json(data)
    registry = load_plugins(ctx.project_dir, ctx.runtime_dir)
    hook_result = registry.fire("session_start", ctx)
    out: dict = {
        "wrapper": registry.wrapper_cmd(ctx),
        "loaded": registry.loaded_plugins,
        "sandbox": registry.sandbox.name,
    }
    workdir = registry.workdir(ctx)
    if workdir:
        out["workdir"] = str(workdir)
    if hook_result.get("prompt_suffix"):
        out["prompt_suffix"] = hook_result["prompt_suffix"]
    if hook_result.get("cancel"):
        out["cancel"] = True
    return out


@register("plugins_event")
def _cmd_plugins_event(path: Path | None, data: dict) -> object:
    """Fire a single plugin hook and return the merged HookResult.

    Input: {"event": "<name>", "ctx": {... IterationContext ...}}
    Output: {"prompt_suffix": "...", "cancel": bool}  (keys omitted when empty)
    """
    from lib.plugin_api import IterationContext
    from lib.plugin_loader import get_registry, load_plugins

    event = str(data.get("event", "")).strip()
    if not event:
        raise ValueError("plugins_event requires 'event' field")
    ctx_dict = data.get("ctx") or {}
    ctx = IterationContext.from_json(ctx_dict)

    registry = get_registry()
    # If no plugins loaded yet, attempt a lazy load using ctx paths so an
    # event fired before plugins_init still hits registered hooks.
    if not registry.loaded_plugins:
        registry = load_plugins(ctx.project_dir, ctx.runtime_dir)

    hook_result = registry.fire(event, ctx)  # type: ignore[arg-type]
    out: dict = {}
    if hook_result.get("prompt_suffix"):
        out["prompt_suffix"] = hook_result["prompt_suffix"]
    if hook_result.get("cancel"):
        out["cancel"] = True
    return out


@register("sandbox_setup")
def _cmd_sandbox_setup(path: Path | None, data: dict) -> object:
    """Call setup() on sandbox and directory provider (if registered).

    Output: {"ok": bool, "workdir": str | null, "errors": [...]}
    Errors in one do not block the other.
    """
    from lib.plugin_api import IterationContext
    from lib.plugin_loader import get_registry, load_plugins

    ctx = IterationContext.from_json(data)
    registry = get_registry()
    if not registry.loaded_plugins:
        registry = load_plugins(ctx.project_dir, ctx.runtime_dir)

    errors: list[str] = []
    try:
        registry.sandbox.setup(ctx)
    except Exception as e:  # noqa: BLE001
        errors.append(f"sandbox.{registry.sandbox.name}.setup: {e}")

    provider = registry.directory_provider
    if provider is not None:
        try:
            provider.setup(ctx)
        except Exception as e:  # noqa: BLE001
            errors.append(f"directory.{provider.name}.setup: {e}")

    out: dict = {"ok": len(errors) == 0}
    if errors:
        out["errors"] = errors

    workdir = registry.workdir(ctx)
    if workdir:
        out["workdir"] = str(workdir)
    return out


@register("sandbox_teardown")
def _cmd_sandbox_teardown(path: Path | None, data: dict) -> object:
    """Call teardown() on directory provider (reverse order) then sandbox.

    Output: {"ok": bool, "errors": [...]}
    """
    from lib.plugin_api import IterationContext
    from lib.plugin_loader import get_registry, load_plugins

    ctx = IterationContext.from_json(data)
    registry = get_registry()
    if not registry.loaded_plugins:
        registry = load_plugins(ctx.project_dir, ctx.runtime_dir)

    errors: list[str] = []
    provider = registry.directory_provider
    if provider is not None:
        try:
            provider.teardown(ctx)
        except Exception as e:  # noqa: BLE001
            errors.append(f"directory.{provider.name}.teardown: {e}")

    try:
        registry.sandbox.teardown(ctx)
    except Exception as e:  # noqa: BLE001
        errors.append(f"sandbox.{registry.sandbox.name}.teardown: {e}")

    out: dict = {"ok": len(errors) == 0}
    if errors:
        out["errors"] = errors
    return out


@register("plugins_workdir")
def _cmd_plugins_workdir(path: Path | None, data: dict) -> object:
    """Resolve the current working directory from the directory provider.

    Output: {"workdir": str | null}
    """
    from lib.plugin_api import IterationContext
    from lib.plugin_loader import get_registry, load_plugins

    ctx = IterationContext.from_json(data)
    registry = get_registry()
    if not registry.loaded_plugins:
        registry = load_plugins(ctx.project_dir, ctx.runtime_dir)

    workdir = registry.workdir(ctx)
    return {"workdir": str(workdir) if workdir else None}


@register("increment_story_attempt")
def _cmd_increment_story_attempt(path: Path | None, data: dict) -> object:
    return {"count": st.increment_story_attempt(path, data["story_id"])}


@register("get_story_attempt_count")
def _cmd_get_story_attempt_count(path: Path | None, data: dict) -> object:
    return {"count": st.get_story_attempt_count(path, data["story_id"])}


@register("prd_set_story_pass")
def _cmd_prd_set_story_pass(path: Path | None, data: dict) -> object:
    updated = st.prd_set_story_pass(path, data["story_id"], data.get("passes", False))
    return {"updated": updated}


@register("prd_add_stories")
def _cmd_prd_add_stories(path: Path | None, data: dict) -> object:
    count = st.prd_add_stories(path, data.get("stories", []))
    return {"count": count}


@register("manifest_update_phase")
def _cmd_manifest_update_phase(path: Path | None, data: dict) -> object:
    st.manifest_update_phase(
        path, data["current_phase"], data["last_completed_phase"]
    )
    return {"ok": True}


@register("adaptive_compute_phases")
def _cmd_adaptive_compute_phases(path: Path | None, data: dict) -> object:
    """Compute adaptive phases from manifest v2 with stories + dependency graph.

    Reads manifest.json, runs compute_phase_count() + group_stories_into_phases(),
    writes back phases + totalPhases, and generates phase-N-plan.md files with
    YAML frontmatter per story.

    Input: path to manifest.json
    Output: {"phases": [...], "totalPhases": N, "phaseCount": N}
    """
    import json as _json

    from lib.adaptive_phase import compute_phase_count, group_stories_into_phases
    from lib.schemas import AdaptiveManifest, COMPLEXITY_SCORE, PlannedStory

    manifest_path = path
    if manifest_path is None:
        raise ValueError("adaptive_compute_phases requires manifest path")

    raw = _json.loads(manifest_path.read_text(encoding="utf-8"))

    # Upgrade v1 manifest to v2 if needed
    if raw.get("version", 1) < 2:
        raw["version"] = 2
        if "stories" not in raw:
            raw["stories"] = []
        if "dependencyGraph" not in raw:
            raw["dependencyGraph"] = {}

    manifest = AdaptiveManifest.model_validate(raw)

    stories = manifest.stories
    dep_graph = manifest.dependency_graph
    budget = manifest.complexity_budget_per_phase

    if not stories:
        manifest_path.write_text(
            _json.dumps(
                manifest.model_dump(by_alias=True),
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        return {"phases": [], "totalPhases": 0, "phaseCount": 0}

    # Compute phase count and grouping
    total_phases = data.get("totalPhases") or compute_phase_count(stories, dep_graph)
    if isinstance(total_phases, str):
        total_phases = int(total_phases)

    phases = group_stories_into_phases(
        stories, dep_graph,
        complexity_budget=float(budget),
        project_name=manifest.project,
    )

    # If computed phases differ from requested, use computed
    actual_phases = phases[:total_phases] if total_phases <= len(phases) else phases
    total_phases = len(actual_phases)

    # Update manifest
    manifest.total_phases = total_phases
    manifest.phases = actual_phases

    # Phase file directory
    phases_dir = manifest_path.parent

    # Write phase plan files with YAML frontmatter
    story_map: dict[str, PlannedStory] = {s.id: s for s in stories}
    for phase in actual_phases:
        plan_path = phases_dir / phase.plan_file
        _write_phase_plan(plan_path, phase, story_map)

    # Write updated manifest
    manifest_path.write_text(
        _json.dumps(
            manifest.model_dump(by_alias=True),
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    return {
        "phases": [
            {
                "number": p.number,
                "title": p.title,
                "planFile": p.plan_file,
                "tasks": p.tasks,
                "complexityBudgetUsed": p.complexity_budget_used,
                "dependencyLayer": p.dependency_layer,
            }
            for p in actual_phases
        ],
        "totalPhases": total_phases,
        "phaseCount": total_phases,
    }


def _write_phase_plan(
    plan_path: Path,
    phase: "ManifestPhase",
    story_map: dict[str, "PlannedStory"],
) -> None:
    """Write a phase-N-plan.md file with YAML frontmatter per story."""
    lines: list[str] = []
    lines.append(f"# {phase.title}")
    lines.append("")
    lines.append(f"branch: {phase.branch_name}")
    lines.append("")

    for sid in phase.tasks:
        story = story_map.get(sid)
        if story is None:
            lines.append(f"## {sid}")
            lines.append("")
            continue

        # YAML frontmatter
        lines.append("---")
        lines.append(f"complexity: {story.complexity.value if hasattr(story.complexity, 'value') else story.complexity}")
        lines.append(f"type: {story.type.value if hasattr(story.type, 'value') else story.type}")
        if story.depends_on:
            lines.append(f"depends_on: {', '.join(story.depends_on)}")
        lines.append("---")
        lines.append("")
        lines.append(f"## {sid}: {story.title}")
        lines.append("")

        for ac in story.acceptance_criteria:
            lines.append(f"- {ac}")

        if story.description and story.description != story.title:
            lines.append("")
            lines.append(story.description)

        lines.append("")

    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@register("adaptive_analyze_plan")
def _cmd_adaptive_analyze_plan(path: Path | None, data: dict) -> object:
    """Read a phase plan markdown, extract all stories with metadata, output JSON.

    Used by universal-plan skill to validate metadata before writing.
    """
    from lib.project import convert_plan_to_prd

    if path is None:
        raise ValueError("adaptive_analyze_plan requires plan file path")

    phase_num = data.get("phase_num", 1)
    total_phases = data.get("total_phases", 1)
    result = convert_plan_to_prd(path, phase_num, total_phases)

    return {
        "stories": result.get("userStories", []),
        "storyCount": len(result.get("userStories", [])),
        "phase": phase_num,
    }


@register("viability_check")
def _cmd_viability_check(path: Path | None, data: dict) -> object:
    from lib.viability import GateContext, check_all
    ctx = GateContext(
        story_id=data.get("story_id", ""),
        story_title=data.get("story_title", ""),
        iteration=data.get("iteration", 0),
        project_dir=Path(data.get("project_dir", ".")),
        prd_file=Path(data.get("prd_file", "")),
        state_file=Path(data.get("state_file", str(path))) if path else Path("."),
        constraints_file=Path(data.get("constraints_file", "")) if data.get("constraints_file") else None,
        concurrent_claude=data.get("concurrent_claude", 0),
        free_mb=data.get("free_mb", 4096),
        counters=data.get("counters", {}),
        prev_hash=data.get("prev_hash", ""),
    )
    result = check_all(ctx)
    return result.to_dict()


@register("crystallize_experience")
def _cmd_crystallize_experience(path: Path | None, data: dict) -> object:
    from lib.experience import crystallize_error
    wiki_dir = Path(data["wiki_dir"]) if data.get("wiki_dir") else None
    added = crystallize_error(
        state_dir=Path(data.get("state_dir", "")),
        error_signature=data.get("error_signature", ""),
        failure_type=data.get("failure_type", ""),
        story_context=data.get("story_context", ""),
        wiki_dir=wiki_dir,
    )
    return {"crystallized": added}


@register("crystallize_batch")
def _cmd_crystallize_batch(path: Path | None, data: dict) -> object:
    from lib.experience import crystallize_batch
    wiki_dir = Path(data["wiki_dir"]) if data.get("wiki_dir") else None
    count = crystallize_batch(Path(data.get("state_dir", "")), wiki_dir=wiki_dir)
    return {"new_rules": count}


@register("layer_check")
def _cmd_layer_check(path: Path | None, data: dict) -> object:
    from lib.layer_guard import check_layer_violations
    from lib.schemas import LayerRule
    from lib.constraints import discover_constraints_path, load_constraints

    project_dir = Path(data.get("project_dir", "."))
    changed_files = data.get("changed_files", [])

    constraints_path = discover_constraints_path(
        Path(data.get("templates_dir", "")) if data.get("templates_dir") else None
    )
    layer_rules: list[LayerRule] = []
    if constraints_path:
        try:
            config = load_constraints(constraints_path)
            layer_rules = config.layer_rules or []
        except Exception:
            pass

    result = check_layer_violations(project_dir, changed_files, layer_rules)
    return json.loads(result.model_dump_json())


@register("quality_check")
def _cmd_quality_check(path: Path | None, data: dict) -> object:
    from lib.quality_gate import detect_quality_commands, run_quality_check
    from lib.schemas import QualityCheckResult as _QCR

    project_dir = Path(data.get("project_dir", "."))

    override = data.get("quality_commands")
    commands = override if override else detect_quality_commands(project_dir)

    if not commands:
        return json.loads(_QCR(passed=True, summary="No quality commands detected").model_dump_json())

    result = run_quality_check(project_dir, commands)
    return json.loads(result.model_dump_json())


# ---------------------------------------------------------------------------
# Recovery outcome tracking (Opt A)
# ---------------------------------------------------------------------------


@register("recovery_record_outcome")
def _cmd_recovery_record_outcome(path: Path | None, data: dict) -> object:
    from lib.recovery import record_recovery_outcome
    config = record_recovery_outcome(
        path,
        data.get("failure_type", ""),
        data.get("action", ""),
        data.get("success", False),
    )
    return json.loads(config.model_dump_json())


@register("recovery_get_last_info")
def _cmd_recovery_get_last_info(path: Path | None, data: dict) -> object:
    from lib.recovery import get_last_recovery_info
    return get_last_recovery_info(path)


# ---------------------------------------------------------------------------
# Entropy trend (Opt B)
# ---------------------------------------------------------------------------


@register("entropy_compute_trend")
def _cmd_entropy_compute_trend(path: Path | None, data: dict) -> object:
    from lib.iteration import compute_entropy_trend
    trend = compute_entropy_trend(data.get("counters", {}))
    return json.loads(trend.model_dump_json())


# ---------------------------------------------------------------------------
# Cross-story entropy (Opt C)
# ---------------------------------------------------------------------------


@register("entropy_init")
def _cmd_entropy_init(path: Path | None, data: dict) -> object:
    from lib.entropy import init_entropy_state
    state = init_entropy_state(path)
    return json.loads(state.model_dump_json())


@register("entropy_update")
def _cmd_entropy_update(path: Path | None, data: dict) -> object:
    from lib.entropy import init_entropy_state, update_entropy_on_iteration, save_entropy_state
    state = init_entropy_state(path)
    state = update_entropy_on_iteration(
        state,
        data.get("exit_code", 0),
        data.get("duration", 0),
        data.get("memory_mb", 0),
    )
    save_entropy_state(state, path)
    return json.loads(state.model_dump_json())


@register("entropy_check")
def _cmd_entropy_check(path: Path | None, data: dict) -> object:
    from lib.entropy import init_entropy_state, should_throttle
    state = init_entropy_state(path)
    return {
        "should_throttle": should_throttle(state),
        "project_health": state.project_health,
        "total_timeouts": state.total_timeouts,
        "total_crashes": state.total_crashes,
        "avg_memory_free_mb": state.avg_memory_free_mb,
    }


@register("entropy_adjusted_budget")
def _cmd_entropy_adjusted_budget(path: Path | None, data: dict) -> object:
    from lib.entropy import init_entropy_state, entropy_adjusted_budget
    state = init_entropy_state(path)
    adjusted = entropy_adjusted_budget(
        data.get("max_iterations", 10),
        data.get("pending_stories", 1),
        state,
    )
    return {"adjusted_budget": adjusted, "original_budget": data.get("max_iterations", 10)}


# ---------------------------------------------------------------------------
# Constraint decay (Opt D)
# ---------------------------------------------------------------------------


@register("constraint_record_hit")
def _cmd_constraint_record_hit(path: Path | None, data: dict) -> object:
    from lib.constraints import discover_constraints_path, record_constraint_hit
    constraints_path = discover_constraints_path(path)
    if not constraints_path:
        return {"ok": False, "error": "constraints.yaml not found"}
    record_constraint_hit(constraints_path, data["rule_id"])
    return {"ok": True}


@register("constraint_decay")
def _cmd_constraint_decay(path: Path | None, data: dict) -> object:
    from lib.constraints import decay_constraints, discover_constraints_path
    constraints_path = discover_constraints_path(path)
    if not constraints_path:
        return {"decayed": 0, "stale": 0}
    return decay_constraints(constraints_path)


# ---------------------------------------------------------------------------
# Proactive prediction (Opt E)
# ---------------------------------------------------------------------------


@register("overseer_predict_memory")
def _cmd_overseer_predict_memory(path: Path | None, data: dict) -> object:
    from lib.overseer import predict_memory_trend
    from datetime import datetime as _dt
    readings = []
    for r in data.get("readings", []):
        ts = _dt.fromisoformat(r["ts"]) if isinstance(r["ts"], str) else r["ts"]
        readings.append((ts, int(r["free_mb"])))
    result = predict_memory_trend(readings, data.get("danger_threshold_mb", 200))
    return json.loads(result.model_dump_json())


@register("overseer_predict_story_risk")
def _cmd_overseer_predict_story_risk(path: Path | None, data: dict) -> object:
    from lib.overseer import predict_story_risk
    history = data.get("context_history", [])
    state = None
    if path and path.exists():
        try:
            from lib.schemas import SessionState
            state = SessionState.from_file(path)
        except Exception:
            pass
    result = predict_story_risk(history, data.get("story_id", ""), state)
    return json.loads(result.model_dump_json())


@register("check_concurrency")
def _cmd_check_concurrency(path: Path | None, data: dict) -> object:
    from lib.concurrency import detect
    self_pid_raw = data.get("self_pid")
    try:
        self_pid = int(self_pid_raw) if self_pid_raw else None
    except (TypeError, ValueError):
        self_pid = None
    return detect(self_pid=self_pid)


# ---------------------------------------------------------------------------
# Lifecycle control handlers
# ---------------------------------------------------------------------------


@register("lifecycle_pause_user")
def _cmd_lifecycle_pause_user(path: Path | None, data: dict) -> object:
    from lib.lifecycle import pause_user
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    return pause_user(runtime_dir, data.get("reason", "user_requested"))


@register("lifecycle_resume")
def _cmd_lifecycle_resume(path: Path | None, data: dict) -> object:
    from lib.lifecycle import resume
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    return resume(runtime_dir)


@register("lifecycle_stop_graceful")
def _cmd_lifecycle_stop_graceful(path: Path | None, data: dict) -> object:
    from lib.lifecycle import stop_graceful
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    return stop_graceful(runtime_dir, data.get("reason", "user_requested"))


@register("lifecycle_retry_story")
def _cmd_lifecycle_retry_story(path: Path | None, data: dict) -> object:
    from lib.lifecycle import retry_story
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    return retry_story(runtime_dir, data.get("story_id", ""))


@register("lifecycle_rollback_story")
def _cmd_lifecycle_rollback_story(path: Path | None, data: dict) -> object:
    from lib.lifecycle import rollback_story
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    return rollback_story(runtime_dir, data.get("story_id", ""))


@register("lifecycle_reset")
def _cmd_lifecycle_reset(path: Path | None, data: dict) -> object:
    from lib.lifecycle import reset_session
    runtime_dir = Path(data.get("runtime_dir", str(path or Path.cwd())))
    project_dir = Path(data.get("project_dir", str(path or Path.cwd())))
    return reset_session(runtime_dir, project_dir, data.get("keep_prd", False))


@register("snapshot_pre_story")
def _cmd_snapshot_pre_story(path: Path | None, data: dict) -> object:
    from lib.lifecycle import snapshot_pre_story
    state_file = Path(data.get("state_file", str(path or Path.cwd() / "session-state.json")))
    project_dir = Path(data.get("project_dir", str(path or Path.cwd())))
    return snapshot_pre_story(state_file, project_dir, data.get("story_id", ""))


@register("restore_pre_story")
def _cmd_restore_pre_story(path: Path | None, data: dict) -> object:
    from lib.lifecycle import restore_pre_story
    state_file = Path(data.get("state_file", str(path or Path.cwd() / "session-state.json")))
    project_dir = Path(data.get("project_dir", str(path or Path.cwd())))
    prd_file = Path(data["prd_file"]) if data.get("prd_file") else None
    return restore_pre_story(state_file, project_dir, data.get("story_id", ""), prd_file)


@register("discard_pre_story_snapshot")
def _cmd_discard_pre_story_snapshot(path: Path | None, data: dict) -> object:
    from lib.lifecycle import discard_pre_story_snapshot
    state_file = Path(data.get("state_file", str(path or Path.cwd() / "session-state.json")))
    project_dir = Path(data.get("project_dir", str(path or Path.cwd())))
    return discard_pre_story_snapshot(state_file, project_dir, data.get("story_id", ""))


@register("story_retry_get")
def _cmd_story_retry_get(path: Path | None, data: dict) -> object:
    from lib.lifecycle import get_story_retry_count
    state_file = Path(data.get("state_file", str(path or Path.cwd() / "session-state.json")))
    return {"story_id": data.get("story_id", ""), "count": get_story_retry_count(state_file, data.get("story_id", ""))}


@register("story_retry_increment")
def _cmd_story_retry_increment(path: Path | None, data: dict) -> object:
    from lib.lifecycle import increment_story_retry, get_max_story_retries
    state_file = Path(data.get("state_file", str(path or Path.cwd() / "session-state.json")))
    story_id = data.get("story_id", "")
    new_count = increment_story_retry(state_file, story_id)
    return {"story_id": story_id, "count": new_count, "max": get_max_story_retries()}


@register("story_retry_reset")
def _cmd_story_retry_reset(path: Path | None, data: dict) -> object:
    from lib.lifecycle import reset_story_retry
    state_file = Path(data.get("state_file", str(path or Path.cwd() / "session-state.json")))
    reset_story_retry(state_file, data.get("story_id", ""))
    return {"ok": True}


def _dispatch(command: str, path: Path | None, data: dict) -> object:
    """Route command to the appropriate function.

    Tries registered handlers first, then compat aliases, then if-chain fallback.
    """

    # Registry lookup (migrated commands)
    if command in _HANDLERS:
        return _HANDLERS[command](path, data)

    # Compat aliases
    aliased = _COMPAT_ALIASES.get(command)
    if aliased and aliased in _HANDLERS:
        return _HANDLERS[aliased](path, data)

    # State commands (remaining — not yet migrated to registry)
    if command == "set_phase":
        return json.loads(
            st.set_phase(
                path,
                data.get("phase_num", 0),
                data.get("total_phases", 0),
                data.get("phase_title", ""),
            ).model_dump_json()
        )

    if command == "reset_for_phase":
        return json.loads(
            st.reset_for_phase(
                path,
                Path(data["prd_path"]) if data.get("prd_path") else Path("."),
            ).model_dump_json()
        )

    if command == "build_recovery_context":
        return st.build_recovery_context(
            path, Path(data["prd_path"]) if data.get("prd_path") else None
        )

    if command == "snapshot_working_tree":
        entry = st.snapshot_working_tree(path, Path(data["project_dir"]), data.get("story_id", ""))
        if entry:
            return json.loads(entry.model_dump_json())
        return None

    if command == "restore_working_tree":
        ok = st.restore_working_tree(path, Path(data["project_dir"]))
        return {"restored": ok}

    # Recovery
    from lib.recovery import (
        classify_failure,
        check_max_attempts,
        handle_failure,
    )

    if command == "handle_recovery":
        return handle_failure(
            path,  # failure_path
            Path(data["state_path"]),
            Path(data["project_dir"]),
            Path(data["ralph_dir"]),
            Path(data["progress_path"]) if data.get("progress_path") else None,
        )

    if command == "classify_failure":
        return classify_failure(
            data.get("exit_code", 0),
            data.get("output_lines", []),
        )

    if command == "check_max_attempts":
        return check_max_attempts(
            data.get("attempt_number", 1),
            data.get("max_attempts", 3),
        )

    # Overseer
    from lib.overseer import (
        add_alert,
        detect_memory_pressure,
        detect_phase_issue,
        detect_spinning,
        detect_stuck_story,
        detect_timeout_escalation,
        init_overseer_status,
        record_action as overseer_record_action,
    )

    if command == "overseer_detect_stuck_story":
        state = SessionState.from_file(path)
        prd = None
        if data.get("prd_path"):
            import json as _json
            prd = _json.loads(Path(data["prd_path"]).read_text(encoding="utf-8"))
        alert = detect_stuck_story(state, prd,
                                   max_story_attempts=data.get("max_story_attempts", 4),
                                   max_timeout_per_story=data.get("max_timeout_per_story", 2))
        return json.loads(alert.model_dump_json()) if alert else None

    if command == "overseer_detect_spinning":
        state = SessionState.from_file(path)
        alert, spin_count = detect_spinning(
            state,
            data.get("prev_pending_count", None),
            data.get("spin_count", 0),
            data.get("max_spin_iterations", 3),
            data.get("prev_head_hash", ""),
            data.get("current_head_hash", ""),
        )
        return {"alert": json.loads(alert.model_dump_json()) if alert else None, "spin_count": spin_count}

    if command == "overseer_detect_timeout_escalation":
        state = SessionState.from_file(path)
        alert = detect_timeout_escalation(state)
        return json.loads(alert.model_dump_json()) if alert else None

    if command == "overseer_detect_memory_pressure":
        alert, free_mb = detect_memory_pressure()
        return {"alert": json.loads(alert.model_dump_json()) if alert else None, "free_mb": free_mb}

    if command == "overseer_detect_phase_issue":
        state = SessionState.from_file(path)
        manifest = None
        if data.get("manifest_path"):
            import json as _json
            manifest = _json.loads(Path(data["manifest_path"]).read_text(encoding="utf-8"))
        alert = detect_phase_issue(state, manifest)
        return json.loads(alert.model_dump_json()) if alert else None

    if command == "overseer_run_checks":
        state = SessionState.from_file(path)
        prd = None
        if data.get("prd_path"):
            import json as _json
            prd = _json.loads(Path(data["prd_path"]).read_text(encoding="utf-8"))

        alerts = []

        alert = detect_stuck_story(
            state, prd,
            max_story_attempts=data.get("max_story_attempts", 4),
            max_timeout_per_story=data.get("max_timeout_per_story", 2),
        )
        if alert:
            alerts.append(alert)

        alert = detect_timeout_escalation(state)
        if alert:
            alerts.append(alert)

        alert, free_mb = detect_memory_pressure()
        if alert:
            alerts.append(alert)

        return {
            "alerts": [json.loads(a.model_dump_json()) for a in alerts],
            "alert_count": len(alerts),
            "free_mb": free_mb,
        }

    if command == "overseer_init_status":
        return json.loads(
            init_overseer_status(
                path, data["project"], data.get("auto_heal", False)
            ).model_dump_json()
        )

    if command == "overseer_update_status":
        from lib.overseer import update_status_snapshot
        return json.loads(
            update_status_snapshot(
                path,
                spin_count=data.get("spin_count"),
                memory_free_mb=data.get("memory_free_mb"),
                tiny_output_count=data.get("tiny_output_count"),
                alert_count=int(data.get("alert_count", 0)),
                check_count=data.get("check_count"),
            ).model_dump_json()
        )

    if command == "overseer_add_alert":
        from lib.schemas import AlertEntry
        alert = AlertEntry(**data)
        return json.loads(add_alert(path, alert).model_dump_json())

    if command == "overseer_record_action":
        return json.loads(
            overseer_record_action(path, data["action_type"], data["target"], data["detail"]).model_dump_json()
        )

    # Project resolution
    from lib.project import (
        convert_plan_to_prd,
        detect_project_dir,
        detect_project_name,
        find_all_projects,
        resolve_runtime_dir,
        resolve_templates_dir,
    )

    if command == "resolve_templates_dir":
        return str(resolve_templates_dir(path))

    if command == "resolve_runtime_dir":
        return str(resolve_runtime_dir(path))

    if command == "detect_project_dir":
        templates = Path(data.get("templates_dir", ""))
        project = detect_project_dir(templates, path)
        return str(project) if project else None

    if command == "detect_project_name":
        return detect_project_name(path)

    if command == "find_all_projects":
        return [str(p) for p in find_all_projects(path)]

    if command == "convert_plan_to_prd":
        result = convert_plan_to_prd(
            path,
            data.get("phase_num", 1),
            data.get("total_phases", 1),
            data.get("project_name", ""),
        )
        return result

    # Health
    from lib.health import get_disk_free_mb, get_memory_free_mb

    if command == "get_disk_free_mb":
        return get_disk_free_mb(path)

    if command == "get_memory_free_mb":
        return get_memory_free_mb()

    # Context history
    from lib.context_history import append_context_entry, build_context_injection

    if command == "append_context":
        history_path = append_context_entry(
            path,
            Path(data.get("project_dir", "")) if data.get("project_dir") else Path("."),
            data.get("iteration", 0),
            data.get("story_id", ""),
            data.get("story_title", ""),
            data.get("exit_code", 0),
            data.get("output", ""),
            data.get("duration_seconds", 0),
        )
        return {"history_file": str(history_path)}

    if command == "build_context_injection":
        return build_context_injection(
            path, data.get("max_entries", 3)
        )

    # Tool audit
    from lib.tool_audit import (
        audit_log,
        parse_tool_calls,
        validate_output,
        validate_tool_calls,
    )

    if command == "audit_tools":
        calls = parse_tool_calls(data.get("output", ""))
        errors = validate_tool_calls(calls)
        audit_path = audit_log(
            path, data.get("iteration", 0), calls, errors
        )
        return {
            "audit_file": str(audit_path),
            "calls_found": len(calls),
            "errors": len(errors),
            "blocked": any(e.severity == "block" for e in errors),
        }

    if command == "audit_output":
        errors = validate_output(data.get("output", ""))
        return {
            "errors": len(errors),
            "blocked": any(e.severity == "block" for e in errors),
            "details": [e.to_dict() for e in errors],
        }

    # Prompt assembly
    from lib.prompt_assembly import assemble_prompt

    if command == "assemble_prompt":
        prompt = assemble_prompt(
            Path(data.get("templates_dir", str(path))),
            path,
            Path(data.get("project_dir", ".")),
            data.get("workspace_root", ""),
            agent=data.get("agent", "coding"),
            story_id=data.get("story_id", ""),
            prd_file=Path(data["prd_file"]) if data.get("prd_file") else None,
        )
        return prompt

    # Handoff
    from lib.handoff import (
        apply_handoff,
        detect_handoff,
        get_current_agent,
        validate_handoff,
    )

    if command == "detect_handoff":
        request = detect_handoff(data.get("output", ""))
        if request is None:
            return None
        valid, error = validate_handoff(request, data.get("current_agent", "coding"))
        return {
            "handoff": request.to_dict(),
            "valid": valid,
            "error": error,
        }

    if command == "apply_handoff":
        state = apply_handoff(
            path,
            detect_handoff(data.get("output", "")) if data.get("output") else None,
            data.get("current_agent", "coding"),
        )
        return json.loads(state.model_dump_json())

    if command == "get_current_agent":
        return get_current_agent(path)

    # Constraints
    from lib.constraints import (
        discover_constraints_path,
        filter_by_agent,
        get_audit_rules,
        load_constraints,
        render_constraint_markdown,
        validate_constraints,
    )

    if command == "load_constraints":
        constraints_path = discover_constraints_path(path)
        if not constraints_path:
            return {"error": "constraints.yaml not found"}
        config = load_constraints(constraints_path)
        return json.loads(config.model_dump_json())

    if command == "render_constraints":
        constraints_path = discover_constraints_path(path)
        if not constraints_path:
            return {"error": "constraints.yaml not found"}
        config = load_constraints(constraints_path)
        agent = data.get("agent", "coding")
        agent_constraints = filter_by_agent(config.constraints, agent)
        return {
            "markdown": render_constraint_markdown(agent_constraints, title="Agent Rules"),
            "count": len(agent_constraints),
            "critical_count": sum(1 for c in agent_constraints if c.critical),
        }

    if command == "get_audit_rules":
        constraints_path = discover_constraints_path(path)
        if not constraints_path:
            return {"error": "constraints.yaml not found"}
        config = load_constraints(constraints_path)
        rules = get_audit_rules(config)
        return {
            "rules": [json.loads(r.model_dump_json()) for r in rules],
            "count": len(rules),
        }

    if command == "validate_constraints":
        constraints_path = discover_constraints_path(path)
        if not constraints_path:
            return {"error": "constraints.yaml not found", "warnings": []}
        config = load_constraints(constraints_path)
        warnings = validate_constraints(config)
        return {"valid": len(warnings) == 0, "warnings": warnings}

    # Workflow guards
    if command == "workflow_validate_prd":
        from lib import workflow_guard as wg
        ok, first_pending, violation = wg.validate_story_order(path)
        return {"ok": ok, "first_pending": first_pending, "violation": violation}

    if command == "workflow_validate_session":
        from lib import workflow_guard as wg
        ok, reason = wg.validate_session_can_start(path)
        return {"ok": ok, "reason": reason}

    if command == "workflow_validate_story_order":
        from lib import workflow_guard as wg
        ok, violation = wg.enforce_sequential_execution(
            path, data.get("current_story_id", "")
        )
        return {"ok": ok, "violation": violation}

    if command == "log_event":
        import fcntl
        import os
        from .tz import now_iso

        runtime_dir = Path(data.get("runtime_dir", os.environ.get("RALPH_RUNTIME_DIR", ".")))
        log_dir = runtime_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        today = now_iso()[:10]
        log_file = log_dir / f"harness-{today}.jsonl"

        record = {
            "ts": now_iso(),
            "level": data.get("level", "INFO").upper(),
            "scope": data.get("scope", "ralph"),
            "event": data.get("event", ""),
        }
        if data.get("session_id"):
            record["session_id"] = data["session_id"]
        if data.get("data"):
            record["data"] = data["data"]

        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        fd = os.open(str(log_file), os.O_CREAT | os.O_WRONLY | os.O_APPEND)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            os.write(fd, line.encode("utf-8"))
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        return {"ok": True}

    # Pre-flight commands
    if command == "preflight_run":
        from lib import preflight as pf
        result = pf.run_preflight(
            path,
            Path(data["templates_dir"]) if data.get("templates_dir") else None,
            data.get("project_dir"),
            data.get("manifest_file"),
            data.get("ralph_auto_install", False),
        )
        return json.loads(result.model_dump_json())

    if command == "preflight_detect_project":
        from lib import preflight as pf
        detected = pf.detect_project_dir(
            path,
            Path(data["templates_dir"]) if data.get("templates_dir") else None,
            data.get("project_dir"),
        )
        return {"project_dir": str(detected) if detected else None}

    if command == "preflight_check_node_modules":
        from lib import preflight as pf
        check = pf.check_node_modules(
            path,
            data.get("auto_install", False),
        )
        return json.loads(check.model_dump_json()) if check else {"ok": True}

    if command == "preflight_auto_populate":
        from lib import preflight as pf
        return pf.auto_populate_descriptions(path)

    # Iteration commands
    if command == "iteration_resolve_timeout":
        from pathlib import Path as _P
        from lib import iteration as it
        runtime_dir = data.get("runtime_dir", "")
        result = it.resolve_timeout(
            path,
            data.get("story_id", ""),
            data.get("story_title", ""),
            data.get("default_timeout", 900),
            data.get("long_timeout", 1200),
            runtime_dir=_P(runtime_dir) if runtime_dir else None,
            counters=data.get("counters"),
        )
        return json.loads(result.model_dump_json())

    if command == "iteration_detect_completions":
        from lib import iteration as it
        result = it.detect_story_completions(
            path,
            data.get("before_completed_ids", []),
        )
        return json.loads(result.model_dump_json())

    if command == "iteration_update_counter_success":
        from lib import iteration as it
        from lib.schemas import CounterState
        counters = CounterState.model_validate(data.get("counters", {}))
        updated = it.update_counter_on_success(counters)
        return json.loads(updated.model_dump_json())

    if command == "iteration_update_counter_timeout":
        from lib import iteration as it
        from lib.schemas import CounterState
        counters = CounterState.model_validate(data.get("counters", {}))
        updated, should_halt = it.update_counter_on_timeout(
            counters, data.get("max_consecutive", 3),
            duration=data.get("duration", 0),
        )
        return json.loads(updated.model_dump_json()) | {"should_halt": should_halt}

    if command == "iteration_update_counter_idle":
        from lib import iteration as it
        from lib.schemas import CounterState
        counters = CounterState.model_validate(data.get("counters", {}))
        updated, should_recover = it.update_counter_on_idle(
            counters, data.get("exit_code", 0), data.get("duration", 0),
            data.get("idle_threshold", 60), data.get("max_consecutive", 3),
        )
        return json.loads(updated.model_dump_json()) | {"should_recover": should_recover}

    if command == "iteration_check_death_loop":
        from lib import iteration as it
        check, new_hash = it.check_death_loop(
            data.get("exit_code", 1), data.get("output", ""),
            Path(data["last_error_hash_file"]) if data.get("last_error_hash_file") else None,
            data.get("max_consecutive", 3),
        )
        return json.loads(check.model_dump_json()) | {"new_hash": new_hash}

    if command == "iteration_check_pause":
        from lib import iteration as it
        result = it.check_pause_state(
            path, data.get("free_mb", 0),
            data.get("pause_cycles", 0), data.get("max_pause_cycles", 10),
            data.get("resume_threshold_mb", 300),
        )
        return json.loads(result.model_dump_json())

    if command == "iteration_check_post_recovery":
        from lib import iteration as it
        return it.check_post_recovery(
            path, Path(data["prd_file"]) if data.get("prd_file") else None,
            data.get("max_failures", 4),
        )

    # Git operation commands
    if command == "git_auto_commit":
        from lib import git_ops as go
        return go.auto_commit_story(
            Path(data["project_dir"]),
            data["story_id"], data["story_title"],
            prev_hash=data.get("prev_hash", ""),
            expected_branch=data.get("expected_branch", ""),
        )

    if command == "git_ensure_gitignore":
        from lib import git_ops as go
        return go.ensure_gitignore(
            Path(data["project_dir"]),
            data.get("entries"),
        )

    if command == "git_archive_branch_change":
        from lib import git_ops as go
        return go.archive_on_branch_change(
            Path(data["prd_file"]),
            Path(data["last_branch_file"]),
            Path(data["archive_dir"]),
        )

    if command == "git_archive_session":
        from lib import git_ops as go
        return go.archive_session(
            Path(data["prd_file"]),
            Path(data["progress_file"]),
            Path(data["last_branch_file"]),
            Path(data["archive_dir"]),
            data.get("reason", ""),
        )

    if command == "git_check_no_changes":
        from lib import git_ops as go
        return go.check_no_changes(
            Path(data["project_dir"]),
            Path(data["last_commit_hash_file"]),
        )

    if command == "git_head_hash":
        from lib import git_ops as go
        h = go.get_head_hash(Path(data["project_dir"]) if data.get("project_dir") else path)
        return {"hash": h}

    if command == "git_has_changes":
        from lib import git_ops as go
        has = go.has_uncommitted_changes(Path(data["project_dir"]) if data.get("project_dir") else path)
        return {"has_changes": has}

    if command == "git_ensure_main_branch":
        from lib import git_ops as go
        return go.ensure_main_branch(Path(data["project_dir"]))

    if command == "git_checkout_branch":
        from lib import git_ops as go
        return go.checkout_branch(Path(data["project_dir"]), data["branch_name"])

    if command == "git_create_feature_branch":
        from lib import git_ops as go
        return go.create_feature_branch(
            Path(data["project_dir"]),
            data["branch_name"],
            base_branch=data.get("base_branch", "main"),
        )

    if command == "git_merge_feature_branch":
        from lib import git_ops as go
        return go.merge_feature_branch(
            Path(data["project_dir"]),
            data["branch_name"],
            message=data.get("message", ""),
            delete_after=data.get("delete_after", True),
        )

    if command == "git_current_branch":
        from lib import git_ops as go
        return {"branch": go.current_branch(Path(data["project_dir"]))}

    # Phase management / signal commands
    if command == "signal_skip_story":
        prd_path = Path(data["prd_path"]) if data.get("prd_path") else None
        st.skip_story(
            data["story_id"], path,
            reason=data.get("reason", "overseer_signal"),
            prd_path=prd_path,
        )
        return {"skipped": True, "story_id": data["story_id"]}

    if command == "phase_ensure_us_final":
        from lib.iteration import ensure_us_final
        prd_path = Path(data["prd_path"]) if data.get("prd_path") else path
        appended = ensure_us_final(
            prd_path,
            data.get("project_name", ""),
            data.get("branch_name", ""),
            data.get("phase_num", 1),
        )
        return {"appended": appended}

    if command == "process_overseer_signal":
        from lib.iteration import process_overseer_signal
        return process_overseer_signal(
            path, data.get("signal", ""),
            Path(data["prd_path"]) if data.get("prd_path") else None,
            data.get("counters", {}),
        )

    if command == "resolve_session_init":
        from lib.iteration import resolve_session_init
        return resolve_session_init(
            path, data.get("project_name", ""), data.get("project_dir", ""),
            data.get("session_name", ""), data.get("tool", "claude"),
            data.get("max_iterations", 10),
        )

    if command == "phase_auto_split":
        from lib.phase import auto_split_phase
        return auto_split_phase(
            Path(data["prd_path"]) if data.get("prd_path") else path,
            Path(data["manifest_path"]) if data.get("manifest_path") else None,
            Path(data["phases_dir"]) if data.get("phases_dir") else None,
            data.get("phase_num", 1), data.get("phase_branch", ""),
        )

    if command == "check_circuit_breaker":
        from lib.phase import check_circuit_breaker
        return check_circuit_breaker(data.get("consecutive_failures", 0), data.get("threshold", 3))

    if command == "check_resume_backoff":
        from lib.recovery import check_resume_backoff
        return check_resume_backoff(path)

    if command == "update_resume_backoff":
        from lib.recovery import update_resume_backoff
        return update_resume_backoff(path, data.get("consecutive", 0))

    if command == "resolve_resume_status":
        from lib.iteration import resolve_resume_status
        return resolve_resume_status(
            path,
            Path(data["manifest_path"]) if data.get("manifest_path") else None,
        )

    # -----------------------------------------------------------------------
    # Tracing
    # -----------------------------------------------------------------------

    if command == "trace_start":
        from lib.tracing import start_span
        span = start_span(
            trace_id=data["trace_id"],
            span_id=data["span_id"],
            parent_id=data.get("parent_id"),
            name=data["name"],
            attributes=data.get("attributes"),
            trace_file=Path(path) if path else None,
        )
        return {"started": True, "span_id": span.span_id, "start_ts": span.start_ts}

    if command == "trace_end":
        from lib.tracing import end_span
        span = end_span(
            trace_id=data["trace_id"],
            span_id=data["span_id"],
            attributes=data.get("attributes"),
            trace_file=path,
        )
        if span is None:
            return {"ended": False, "error": "span_not_found"}
        return {
            "ended": True,
            "span_id": span.span_id,
            "duration_ms": span.duration_ms,
            "end_ts": span.end_ts,
        }

    if command == "trace_read":
        from lib.tracing import read_spans, build_trace_tree
        spans = read_spans(path, data.get("trace_id"))
        if data.get("tree"):
            return build_trace_tree(spans)
        return {"spans": spans, "count": len(spans)}

    if command == "trace_summary":
        from lib.tracing import get_story_trace_summary
        return get_story_trace_summary(path, data.get("story_id", ""))

    raise ValueError(f"Unknown command: {command}")


if __name__ == "__main__":
    main()
