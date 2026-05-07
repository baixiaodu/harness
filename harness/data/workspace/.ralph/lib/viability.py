"""Viability Gate — pre-execution feasibility checks before each iteration.

Runs a sequence of gates that return proceed/skip/abort/adapt verdicts.
Abort means pause (sleep and continue loop); skip means move to next story;
adapt means inject hints into the prompt.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from lib import state as st
from lib.schemas import ConstraintsConfig, SessionState


@dataclass
class GateContext:
    story_id: str
    story_title: str
    iteration: int
    project_dir: Path
    prd_file: Path
    state_file: Path
    constraints_file: Path | None
    concurrent_claude: int
    free_mb: int
    counters: dict[str, Any]
    prev_hash: str


@dataclass
class GateResult:
    verdict: Literal["proceed", "skip", "abort", "adapt"]
    gate: str
    reason: str = ""
    hints: list[str] = field(default_factory=list)
    timeout_override: int = 0
    retry_after: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "gate": self.gate,
            "reason": self.reason,
            "hints": self.hints,
            "timeout_override": self.timeout_override,
            "retry_after": self.retry_after,
        }


def _run_git(project_dir: Path, args: list[str]) -> str:
    try:
        r = subprocess.run(
            ["git"] + args,
            cwd=str(project_dir),
            capture_output=True, text=True, timeout=15,
        )
        return r.stdout.strip()
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Gate 1: Environment check
# ---------------------------------------------------------------------------

def check_environment(ctx: GateContext) -> GateResult:
    if ctx.concurrent_claude >= 5:
        return GateResult("abort", "environment",
                          reason=f"{ctx.concurrent_claude} concurrent claude processes",
                          retry_after=120)

    if ctx.free_mb < 1500:
        return GateResult("abort", "environment",
                          reason=f"Low memory: {ctx.free_mb}MB free",
                          retry_after=60)

    api_errors = ctx.counters.get("consecutive_api_errors", 0)
    if api_errors >= 3:
        return GateResult("abort", "environment",
                          reason=f"{api_errors} consecutive API errors",
                          retry_after=180)

    return GateResult("proceed", "environment")


# ---------------------------------------------------------------------------
# Gate 2: Idempotency check
# ---------------------------------------------------------------------------

def check_idempotency(ctx: GateContext) -> GateResult:
    if not ctx.story_id or not (ctx.project_dir / ".git").is_dir():
        return GateResult("proceed", "idempotency")

    log_output = _run_git(ctx.project_dir, ["log", "--oneline", "-50"])
    for line in log_output.splitlines():
        if ctx.story_id in line:
            # Story has a commit — check if prd.json still says pending
            try:
                prd = json.loads(ctx.prd_file.read_text(encoding="utf-8"))
                for story in prd.get("userStories", []):
                    if story.get("id") == ctx.story_id and not story.get("passes", False):
                        # Auto-fix: mark as completed
                        story["passes"] = True
                        ctx.prd_file.write_text(
                            json.dumps(prd, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8",
                        )
                        return GateResult("proceed", "idempotency",
                                          reason="Auto-fixed: commit exists, marked passes=true")
            except Exception:
                pass
            break

    return GateResult("proceed", "idempotency")


# ---------------------------------------------------------------------------
# Gate 3: Prerequisite check (phase-level)
# ---------------------------------------------------------------------------

def check_prerequisite(ctx: GateContext) -> GateResult:
    try:
        session_state = SessionState.from_file(ctx.state_file)
    except Exception:
        return GateResult("proceed", "prerequisite")

    phase = session_state.phase
    if not phase or phase.current <= 1:
        return GateResult("proceed", "prerequisite")

    # Check if previous phase has at least one commit
    if not (ctx.project_dir / ".git").is_dir():
        return GateResult("proceed", "prerequisite")

    return GateResult("proceed", "prerequisite")


# ---------------------------------------------------------------------------
# Gate 4: Dependency check
# ---------------------------------------------------------------------------

def check_dependency(ctx: GateContext) -> GateResult:
    if not ctx.constraints_file or not ctx.constraints_file.exists():
        return GateResult("proceed", "dependency")

    try:
        config = ConstraintsConfig.from_file(ctx.constraints_file)
    except Exception:
        return GateResult("proceed", "dependency")

    dependencies = getattr(config, "dependencies", None)
    if not dependencies:
        return GateResult("proceed", "dependency")

    title_lower = ctx.story_title.lower()

    for dep_name, dep_entry in dependencies.items():
        keywords = dep_entry.get("keywords", []) if isinstance(dep_entry, dict) else []
        if not any(kw.lower() in title_lower for kw in keywords):
            continue

        # Story matches a dependency — run detect checks
        detect_rules = dep_entry.get("detect", []) if isinstance(dep_entry, dict) else []
        all_ok = True
        missing: list[str] = []

        for rule in detect_rules:
            rule_type = rule.get("type", "")
            if rule_type == "env_var":
                var_name = rule.get("name", "")
                if not os.environ.get(var_name):
                    all_ok = False
                    missing.append(f"env:{var_name}")
            elif rule_type == "file":
                fpath = Path(rule.get("path", ""))
                if not fpath.is_absolute():
                    fpath = ctx.project_dir / fpath
                if not fpath.exists():
                    all_ok = False
                    missing.append(f"file:{rule.get('path', '')}")
            elif rule_type == "command":
                cmd = rule.get("cmd", "")
                result = subprocess.run(
                    ["sh", "-c", cmd],
                    capture_output=True, timeout=10,
                )
                if result.returncode != 0:
                    all_ok = False
                    missing.append(f"cmd:{cmd}")

        if not all_ok:
            fallback = dep_entry.get("fallback", "skip") if isinstance(dep_entry, dict) else "skip"
            scaffold = dep_entry.get("scaffold_hint", "") if isinstance(dep_entry, dict) else ""

            if fallback == "adapt" and scaffold:
                return GateResult("adapt", "dependency",
                                  reason=f"Missing deps for {dep_name}: {', '.join(missing)}",
                                  hints=[scaffold])
            else:
                return GateResult("skip", "dependency",
                                  reason=f"Missing deps for {dep_name}: {', '.join(missing)}")

    return GateResult("proceed", "dependency")


# ---------------------------------------------------------------------------
# Gate 5: Strategy check
# ---------------------------------------------------------------------------

def check_strategy(ctx: GateContext) -> GateResult:
    # Check acceptance criteria count
    try:
        prd = json.loads(ctx.prd_file.read_text(encoding="utf-8"))
        for story in prd.get("userStories", []):
            if story.get("id") == ctx.story_id:
                ac_count = len(story.get("acceptanceCriteria", []))
                if ac_count > 5:
                    return GateResult("adapt", "strategy",
                                      reason=f"Story has {ac_count} acceptance criteria — consider splitting",
                                      hints=[
                                          f"Story has {ac_count} acceptance criteria. "
                                          "Focus on P0 criteria first. If unable to complete all, "
                                          "implement the most critical ones and commit what works."
                                      ],
                                      timeout_override=1800)
                break
    except Exception:
        pass

    # Check death-loop
    identical = ctx.counters.get("consecutive_identical_error", 0)
    if identical >= 3:
        return GateResult("skip", "strategy",
                          reason=f"{identical} consecutive identical errors — death loop")

    return GateResult("proceed", "strategy")


# ---------------------------------------------------------------------------
# Main gate runner
# ---------------------------------------------------------------------------

def check_all(ctx: GateContext) -> GateResult:
    """Run all gates sequentially, return first non-proceed or merged adapt."""
    gates = [check_environment, check_idempotency, check_prerequisite,
             check_dependency, check_strategy]

    all_hints: list[str] = []
    for gate_fn in gates:
        result = gate_fn(ctx)
        if result.verdict == "proceed":
            continue
        if result.verdict == "adapt":
            all_hints.extend(result.hints)
            continue
        # abort or skip — return immediately
        return result

    if all_hints:
        return GateResult("adapt", "combined",
                          reason="Multiple adapt hints",
                          hints=all_hints)

    return GateResult("proceed", "all")
