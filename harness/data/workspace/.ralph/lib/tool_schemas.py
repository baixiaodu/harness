"""Tool schema definitions for prompt injection (Step 1 of the 7-Step Agent Loop).

Provides formal descriptions of all tools available to the model so it can
make correct tool calls. Schemas are injected into the assembled prompt as
markdown, matching the format the model already uses (XML tags in output).
"""

from __future__ import annotations


class ToolParam:
    """Schema for a single tool parameter."""

    def __init__(
        self,
        name: str,
        param_type: str,
        required: bool,
        description: str,
    ) -> None:
        self.name = name
        self.param_type = param_type
        self.required = required
        self.description = description


class ToolSchema:
    """Schema for a single tool."""

    def __init__(self, name: str, description: str, params: list[ToolParam]) -> None:
        self.name = name
        self.description = description
        self.params = params


# ---------------------------------------------------------------------------
# Canonical tool schemas
# ---------------------------------------------------------------------------

SCHEMAS: list[ToolSchema] = [
    ToolSchema(
        name="Read",
        description="Read the contents of a file from the filesystem.",
        params=[
            ToolParam("file_path", "string", True, "Absolute path to the file to read"),
            ToolParam("offset", "integer", False, "Line number to start reading from (1-based)"),
            ToolParam("limit", "integer", False, "Maximum number of lines to read"),
        ],
    ),
    ToolSchema(
        name="Edit",
        description="Replace a specific string in a file with another string. The old_string must be unique in the file.",
        params=[
            ToolParam("file_path", "string", True, "Absolute path to the file to edit"),
            ToolParam("old_string", "string", True, "Exact text to replace (must be unique in the file)"),
            ToolParam("new_string", "string", True, "Replacement text"),
        ],
    ),
    ToolSchema(
        name="Write",
        description="Write new content to a file, overwriting it if it already exists.",
        params=[
            ToolParam("file_path", "string", True, "Absolute path to the file to write"),
            ToolParam("content", "string", True, "Full content to write to the file"),
        ],
    ),
    ToolSchema(
        name="Bash",
        description="Execute a shell command. Always use absolute paths. Dangerous commands (rm -rf, git push --force, etc.) may be blocked.",
        params=[
            ToolParam("command", "string", True, "Shell command to execute"),
            ToolParam("description", "string", False, "Short description of what the command does (for audit logs)"),
        ],
    ),
    ToolSchema(
        name="Grep",
        description="Search for a pattern in file contents using ripgrep-compatible regex.",
        params=[
            ToolParam("pattern", "string", True, "Regular expression pattern to search for"),
            ToolParam("path", "string", False, "File or directory to search in (default: current directory)"),
            ToolParam("glob", "string", False, "File glob pattern to filter results (e.g. '*.py')"),
        ],
    ),
    ToolSchema(
        name="Glob",
        description="Find files matching a glob pattern.",
        params=[
            ToolParam("pattern", "string", True, "Glob pattern (e.g. 'src/**/*.ts')"),
            ToolParam("path", "string", False, "Directory to search in"),
        ],
    ),
    ToolSchema(
        name="Agent",
        description="Spawn a sub-agent to perform research, exploration, or implementation tasks in parallel.",
        params=[
            ToolParam("description", "string", True, "Short description of the task"),
            ToolParam("prompt", "string", True, "Full prompt/instructions for the sub-agent"),
            ToolParam("subagent_type", "string", False, "Type of sub-agent to use (e.g. 'Explore', 'Plan')"),
        ],
    ),
]


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def _format_param(p: ToolParam) -> str:
    req = "(required)" if p.required else "(optional)"
    return f"  - `{p.name}`: {p.param_type} {req} — {p.description}"


def format_schemas_as_markdown() -> str:
    """Format all tool schemas as a markdown block for prompt injection."""
    lines = [
        "",
        "## Available Tools",
        "",
        "You have access to the following tools. When you use a tool, report it in your output using the `<tool_call>` XML format described in the Tool Usage Reporting section.",
        "",
    ]
    for schema in SCHEMAS:
        lines.append(f"### {schema.name}")
        lines.append(f"{schema.description}")
        lines.append("")
        lines.append("Parameters:")
        for param in schema.params:
            lines.append(_format_param(param))
        lines.append("")

    lines.append("---")
    return "\n".join(lines)


def get_schema_for_tool(name: str) -> ToolSchema | None:
    """Look up a single tool schema by name."""
    for schema in SCHEMAS:
        if schema.name == name:
            return schema
    return None
