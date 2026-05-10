"""Prompt assembly with Lost-in-the-Middle optimization.

Key insight from research: LLMs pay disproportionate attention to the
beginning and end of long contexts, while middle content fades. This module
ensures critical rules appear at BOTH the head (full context) and tail
(fresh in context window) of the assembled prompt.

Constraints are loaded from ``constraints.yaml`` and rendered as (DON'T, DO)
pairs. This is the single source of truth for behavioral rules.
"""

from __future__ import annotations

import os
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
from lib.wiki_context import (
    build_file_index_injection,
    build_proactive_wiki_injection,
    build_wiki_injection,
)


def assemble_prompt(
    templates_dir: Path,
    runtime_dir: Path,
    project_dir: Path,
    workspace_root: str,
    agent: str = "coding",
    story_id: str = "",
    prd_file: Path | None = None,
) -> str:
    """Assemble the full prompt with Lost-in-the-Middle optimization.

    Structure (intentional):
      1. Project context (head)
      2. CLAUDE.md
      3. Behavioral constraints from constraints.yaml (head — all rules)
      4. Agent-specific prompt (task descriptions, formats, reference tables)
      5. Tool schemas
      6. Progress file injection (Codebase Patterns + recent progress — head)
      7. Wiki injection (proactive content or lightweight hint)
      7b. File index injection (wiki sources → precise file pointers)
      8. Context history injection
      9. CRITICAL constraints reminder (tail)

    Critical constraints appear in both position 3 (within full constraints)
    and position 9 (at the very end), maximizing the chance the model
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

    # 6. Progress file injection (Codebase Patterns + recent progress)
    progress_path = runtime_dir / "state" / "progress.txt"
    if progress_path.exists():
        progress_text = progress_path.read_text(encoding="utf-8").strip()
        if progress_text:
            # Inject at head (position 6a) — Codebase Patterns are critical for recovery
            parts.append(
                "## Progress & Codebase Patterns (from progress.txt)\n\n"
                "The following is your progress file. **Codebase Patterns** at the top "
                "are critical — read them before starting any story.\n\n"
                f"{progress_text}\n\n---\n"
            )

    # 7. Wiki injection — proactive content matching (fallback to lightweight hint)
    proactive_disabled = os.environ.get("RALPH_WIKI_PROACTIVE", "true").lower() in ("false", "0", "no")
    proactive = ""
    if not proactive_disabled and story_id and prd_file and prd_file.exists():
        proactive = build_proactive_wiki_injection(workspace_root, prd_file, story_id, project_dir=project_dir)
    if proactive:
        parts.append(proactive)
    else:
        wiki_injection = build_wiki_injection(workspace_root, project_dir=project_dir)
        if wiki_injection:
            parts.append(wiki_injection)

    # 7b. File index injection — precise file pointers from wiki sources
    file_index_disabled = os.environ.get("RALPH_WIKI_FILE_INDEX", "true").lower() in ("false", "0", "no")
    if not file_index_disabled and story_id and prd_file and prd_file.exists():
        file_index = build_file_index_injection(
            workspace_root, project_dir, prd_file, story_id
        )
        if file_index:
            parts.append(file_index)

    # 8. Context history injection
    context_injection = build_context_injection(runtime_dir, max_entries=3)
    if context_injection:
        parts.append(context_injection)

    # 8b. Viability gate hints (if present)
    gate_hints_file = runtime_dir / "state" / ".gate-hints"
    if gate_hints_file.exists():
        gate_hints = gate_hints_file.read_text(encoding="utf-8").strip()
        if gate_hints:
            parts.append(
                "## Viability Gate Hints\n\n"
                "The following hints were generated by pre-execution checks. "
                "Follow them to maximize the chance of success:\n\n"
                f"{gate_hints}\n"
            )
            # Clear after reading (one-shot)
            gate_hints_file.unlink(missing_ok=True)

    # 9. CRITICAL constraints reminder (tail)
    if agent_constraints:
        reminder = render_critical_reminder(agent_constraints)
        if reminder:
            parts.append(reminder)

    return "\n\n".join(parts)
