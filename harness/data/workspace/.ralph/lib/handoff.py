"""Agent handoff detection and state management.

Implements Step 3 of the 7-Step Agent Loop: if the model requests a handoff,
update the current agent and restart the next iteration with the new agent's
prompt.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from . import schemas
from .tz import CST8

# Valid agent names that have corresponding prompt files in prompts/
VALID_AGENTS = {"coding", "init", "reviewer"}

DEFAULT_AGENT = "coding"


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

_HANDOFF_RE = re.compile(
    r"<handoff\s+to=\"([^\"]+)\"\s+reason=\"([^\"]*)\"\s*/?>",
    re.IGNORECASE,
)


class HandoffRequest:
    """Parsed handoff request from model output."""

    def __init__(self, to_agent: str, reason: str) -> None:
        self.to_agent = to_agent
        self.reason = reason

    def to_dict(self) -> dict:
        return {"to_agent": self.to_agent, "reason": self.reason}


def detect_handoff(output: str) -> HandoffRequest | None:
    """Parse the first <handoff> tag from model output.

    Returns None if no handoff tag is found.
    """
    if not output:
        return None

    match = _HANDOFF_RE.search(output)
    if not match:
        return None

    to_agent = match.group(1).strip().lower()
    reason = match.group(2).strip()
    return HandoffRequest(to_agent, reason)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_handoff(request: HandoffRequest, current_agent: str) -> tuple[bool, str]:
    """Validate a handoff request.

    Returns (is_valid, error_message).
    """
    if not request.to_agent:
        return False, "Handoff target agent is empty"

    if request.to_agent == current_agent:
        return False, f"Handoff to same agent '{current_agent}' — ignored"

    if request.to_agent not in VALID_AGENTS:
        return False, (
            f"Unknown agent '{request.to_agent}'. "
            f"Valid agents: {', '.join(sorted(VALID_AGENTS))}"
        )

    return True, ""


# ---------------------------------------------------------------------------
# State mutation
# ---------------------------------------------------------------------------


def apply_handoff(
    state_path: Path,
    request: HandoffRequest,
    current_agent: str,
) -> schemas.SessionState:
    """Update session state with the handoff.

    Returns the updated state.
    """
    state = schemas.SessionState.from_file(state_path)

    entry = schemas.HandoffEntry(
        from_agent=current_agent,
        to_agent=request.to_agent,
        reason=request.reason,
        timestamp=datetime.now(CST8),
    )
    state.handoff_history.append(entry)
    state.current_agent = request.to_agent

    state.to_file(state_path)
    return state


def get_current_agent(state_path: Path) -> str:
    """Read the current agent from session state.

    Returns DEFAULT_AGENT if state file doesn't exist or field is empty.
    """
    if not state_path.exists():
        return DEFAULT_AGENT

    try:
        state = schemas.SessionState.from_file(state_path)
        return state.current_agent or DEFAULT_AGENT
    except Exception:
        return DEFAULT_AGENT


# ---------------------------------------------------------------------------
# Prompt resolution
# ---------------------------------------------------------------------------


def resolve_agent_prompt(templates_dir: Path, agent: str) -> Path | None:
    """Resolve the prompt file for a given agent.

    Priority:
      1. prompts/{agent}.md
      2. prompt.md (fallback)

    Returns None if neither exists.
    """
    prompts_dir = templates_dir / "prompts"
    agent_prompt = prompts_dir / f"{agent}.md"

    if agent_prompt.exists():
        return agent_prompt

    fallback = templates_dir / "prompt.md"
    if fallback.exists():
        return fallback

    return None
