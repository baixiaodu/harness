"""Prompt assembly with Lost-in-the-Middle optimization.

Key insight from research: LLMs pay disproportionate attention to the
beginning and end of long contexts, while middle content fades. This module
ensures critical rules appear at BOTH the head (full context) and tail
(fresh in context window) of the assembled prompt.

Constraints are loaded from ``constraints.yaml`` and rendered as (DON'T, DO)
pairs. This is the single source of truth for behavioral rules.
"""

from __future__ import annotations

from pathlib import Path

from lib.constraints import (
    discover_constraints_path,
    filter_by_agent,
    load_constraints,
    render_constraint_markdown,
    render_critical_reminder,
)
from lib.context_history import build_context_injection
from lib.tool_schemas import format_schemas_as_markdown


def assemble_prompt(
    templates_dir: Path,
    runtime_dir: Path,
    project_dir: Path,
    workspace_root: str,
    agent: str = "coding",
) -> str:
    """Assemble the full prompt with Lost-in-the-Middle optimization.

    Structure (intentional):
      1. Project context (head)
      2. CLAUDE.md
      3. Behavioral constraints from constraints.yaml (head — all rules)
      4. Agent-specific prompt (task descriptions, formats, reference tables)
      5. Tool schemas
      6. Context history injection
      7. CRITICAL constraints reminder (tail)

    Critical constraints appear in both position 3 (within full constraints)
    and position 7 (at the very end), maximizing the chance the model
    remembers and follows them.
    """
    parts: list[str] = []

    # 1. Project context (head)
    project_name = project_dir.name if project_dir else "unknown"
    parts.append(
        f"# Project Context (auto-injected by ralph.sh)\n\n"
        f"**PROJECT_NAME**: {project_name}\n"
        f"**PROJECT_DIR**: {project_dir}\n"
        f"**RALPH_RUNTIME_DIR**: {runtime_dir}\n"
        f"**WORKSPACE_ROOT**: {workspace_root}\n"
        f"**CURRENT_AGENT**: {agent}\n\n---\n"
    )

    # 2. CLAUDE.md
    claude_md_path = templates_dir / "CLAUDE.md"
    if claude_md_path.exists():
        parts.append(claude_md_path.read_text(encoding="utf-8"))
        parts.append("\n---\n")

    # 3. Behavioral constraints from constraints.yaml (head)
    constraints_path = discover_constraints_path(templates_dir)
    agent_constraints: list = []
    if constraints_path:
        config = load_constraints(constraints_path)
        agent_constraints = filter_by_agent(config.constraints, agent)

        if agent_constraints:
            parts.append("# Behavioral Constraints\n\n")
            parts.append(
                "The following constraints define what you **MUST** and **MUST NOT** do. "
                "Each constraint is phrased as a pair: **DON'T** (forbidden) and **DO** (required).\n\n"
            )
            constraints_md = render_constraint_markdown(
                agent_constraints,
                title="Agent Rules",
            )
            parts.append(constraints_md)
            parts.append("\n---\n")

    # 4. Agent-specific prompt (task description, steps, formats, reference tables)
    prompts_dir = templates_dir / "prompts"
    agent_prompt_path = prompts_dir / f"{agent}.md"
    prompt_md_path = templates_dir / "prompt.md"

    if agent_prompt_path.exists():
        parts.append(agent_prompt_path.read_text(encoding="utf-8"))
    elif prompt_md_path.exists():
        parts.append(prompt_md_path.read_text(encoding="utf-8"))

    # 5. Tool schemas
    tool_schemas = format_schemas_as_markdown()
    if tool_schemas:
        parts.append(tool_schemas)

    # 6. Context history injection
    context_injection = build_context_injection(runtime_dir, max_entries=3)
    if context_injection:
        parts.append(context_injection)

    # 7. CRITICAL constraints reminder (tail)
    if agent_constraints:
        reminder = render_critical_reminder(agent_constraints)
        if reminder:
            parts.append(reminder)

    return "\n\n".join(parts)
