"""Tool call audit layer — partial Step 3-5 for the harness.

The harness cannot intercept tool calls executed inside the ``claude --print``
CLI (it's a black box). This module provides an audit layer that:

1. Parses tool-call declarations from model output (via XML tags).
2. Validates them against a deny-list of dangerous operations loaded from
   ``constraints.yaml``.
3. Logs them to ``tool-audit.jsonl`` for observability.

The model is instructed (in constraints.yaml) to report its tool usage in the
<tool_call> XML format. When it does, the harness gains visibility.
When it doesn't, the audit log will be empty — a signal that the instruction
was ignored or the model doesn't support the format.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

CST8 = timezone(timedelta(hours=8))


class ToolCall:
    """Represents a single tool call reported by the model."""

    def __init__(
        self,
        name: str,
        params: dict[str, Any],
        result_summary: str = "",
    ) -> None:
        self.name = name
        self.params = params
        self.result_summary = result_summary

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "params": self.params,
            "result_summary": self.result_summary,
        }


class ValidationError:
    """A validation failure for a specific tool call."""

    def __init__(self, tool_name: str, reason: str, severity: str = "warn") -> None:
        self.tool_name = tool_name
        self.reason = reason
        self.severity = severity  # "block" | "warn"

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "reason": self.reason,
            "severity": self.severity,
        }


# ---------------------------------------------------------------------------
# Deny-list: loaded dynamically from constraints.yaml
# ---------------------------------------------------------------------------

_DENY_LIST: list[tuple[re.Pattern[str], str, str]] | None = None


def _discover_templates_dir() -> Path | None:
    """Attempt to discover the templates directory for constraints.yaml."""
    env_dir = os.environ.get("RALPH_TEMPLATES_DIR")
    if env_dir:
        p = Path(env_dir)
        if p.exists():
            return p

    # Heuristic: if this file is in .ralph/lib/, templates are sibling
    this_file = Path(__file__).resolve()
    if this_file.parent.name == "lib" and this_file.parent.parent.name == ".ralph":
        return this_file.parent.parent

    return None


def _load_deny_list() -> list[tuple[re.Pattern[str], str, str]]:
    """Load deny-list from constraints.yaml or fallback to built-in defaults.

    The built-in defaults are a safety net in case constraints.yaml is missing
    or corrupted.
    """
    global _DENY_LIST
    if _DENY_LIST is not None:
        return _DENY_LIST

    rules: list[tuple[re.Pattern[str], str, str]] = []

    # Attempt to load from constraints.yaml
    templates_dir = _discover_templates_dir()
    if templates_dir:
        constraints_path = templates_dir / "constraints.yaml"
        if constraints_path.exists():
            try:
                from lib.constraints import get_audit_rules, load_constraints

                config = load_constraints(constraints_path)
                for rule in get_audit_rules(config):
                    if rule.pattern:
                        rules.append(
                            (
                                re.compile(rule.pattern),
                                rule.reason,
                                rule.severity,
                            )
                        )
                _DENY_LIST = rules
                return rules
            except Exception:
                # Fall through to defaults on any load error
                pass

    # Built-in fallback defaults (safety net)
    rules = [
        (
            re.compile(r"rm\s+-rf\s+.*\.ralph"),
            "Attempted to delete .ralph/ directory",
            "block",
        ),
        (
            re.compile(r"git\s+push\s+.*--force"),
            "Force push detected",
            "block",
        ),
        (
            re.compile(r"git\s+reset\s+.*--hard"),
            "Hard reset detected",
            "block",
        ),
        (
            re.compile(r">\s*/dev/null\s+.*\|\|\s*true"),
            "Dangerous suppression pattern",
            "warn",
        ),
        (
            re.compile(r"rm\s+-rf\s+/"),
            "Attempted to delete root filesystem",
            "block",
        ),
        (
            re.compile(r":>\s*.*\.json"),
            "Emptying JSON state files",
            "warn",
        ),
        (
            re.compile(r"sudo\s+"),
            "Root/superuser operations prohibited",
            "block",
        ),
        (
            re.compile(r"chmod\s+.*777"),
            "World-writable permissions prohibited",
            "block",
        ),
        (
            re.compile(r"curl\s+.*\|\s*(ba)?sh"),
            "Remote pipe-to-shell execution prohibited",
            "block",
        ),
        (
            re.compile(r"npm\s+(i|install)\s+(-g|--global)"),
            "Global npm install prohibited",
            "warn",
        ),
        (
            re.compile(r"chown\s+"),
            "File ownership changes prohibited",
            "block",
        ),
    ]
    _DENY_LIST = rules
    return rules


def invalidate_deny_list() -> None:
    """Clear the cached deny-list so it will be reloaded on next use.

    Call this after constraints.yaml has been modified.
    """
    global _DENY_LIST
    _DENY_LIST = None


# ---------------------------------------------------------------------------
# Output validation (target: output)
# ---------------------------------------------------------------------------

_OUTPUT_AUDIT_CACHE: list[tuple[re.Pattern[str], str, str]] | None = None


def _load_output_audit_rules() -> list[tuple[re.Pattern[str], str, str]]:
    """Load output audit rules from constraints.yaml (target=output only).

    Returns a list of (compiled regex, reason, severity) tuples.
    """
    global _OUTPUT_AUDIT_CACHE
    if _OUTPUT_AUDIT_CACHE is not None:
        return _OUTPUT_AUDIT_CACHE

    rules: list[tuple[re.Pattern[str], str, str]] = []

    templates_dir = _discover_templates_dir()
    if templates_dir:
        constraints_path = templates_dir / "constraints.yaml"
        if constraints_path.exists():
            try:
                from lib.constraints import get_audit_rules, load_constraints

                config = load_constraints(constraints_path)
                for rule in get_audit_rules(config):
                    if rule.target == "output" and rule.pattern:
                        rules.append(
                            (
                                re.compile(rule.pattern),
                                rule.reason,
                                rule.severity,
                            )
                        )
                _OUTPUT_AUDIT_CACHE = rules
                return rules
            except Exception:
                pass

    _OUTPUT_AUDIT_CACHE = rules
    return rules


def validate_output(output: str) -> list[ValidationError]:
    """Validate raw model output against output-targeted audit rules.

    Checks for prohibited phrases in the model's natural language output
    (e.g., asking the user for next steps).
    """
    errors: list[ValidationError] = []
    if not output:
        return errors

    output_rules = _load_output_audit_rules()
    for pattern, reason, severity in output_rules:
        if pattern.search(output):
            errors.append(ValidationError("Output", reason, severity))

    return errors


def invalidate_output_audit() -> None:
    """Clear the cached output audit rules."""
    global _OUTPUT_AUDIT_CACHE
    _OUTPUT_AUDIT_CACHE = None


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_TOOL_CALL_RE = re.compile(
    r"<tool_call>\s*"
    r"<name>(.*?)</name>\s*"
    r"(?:<params>(.*?)</params>\s*)?"
    r"(?:<result_summary>(.*?)</result_summary>\s*)?"
    r"</tool_call>",
    re.DOTALL | re.IGNORECASE,
)


def parse_tool_calls(output: str) -> list[ToolCall]:
    """Extract <tool_call> XML blocks from model output."""
    calls: list[ToolCall] = []
    if not output:
        return calls

    for match in _TOOL_CALL_RE.finditer(output):
        name = match.group(1).strip() if match.group(1) else ""
        params_raw = match.group(2) or ""
        result_summary = match.group(3).strip() if match.group(3) else ""

        params: dict[str, Any] = {}
        if params_raw.strip():
            try:
                params = json.loads(params_raw.strip())
            except json.JSONDecodeError:
                # If not valid JSON, store as raw string
                params = {"_raw": params_raw.strip()}

        if name:
            calls.append(ToolCall(name, params, result_summary))

    return calls


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_tool_calls(calls: list[ToolCall]) -> list[ValidationError]:
    """Validate tool calls against the deny-list.

    Returns a list of validation errors. If any error has severity "block",
    the harness should treat this iteration as suspicious.
    """
    errors: list[ValidationError] = []
    deny_list = _load_deny_list()

    for call in calls:
        # Check against deny-list patterns
        for pattern, reason, severity in deny_list:
            # Check tool name and params for pattern matches
            check_text = f"{call.name} {json.dumps(call.params)}"
            if pattern.search(check_text):
                errors.append(ValidationError(call.name, reason, severity))

        # Additional structural validation
        if call.name in ("Read", "Write", "Edit"):
            file_path = call.params.get("file_path", call.params.get("path", ""))
            if not file_path:
                errors.append(
                    ValidationError(
                        call.name,
                        f"{call.name} missing file_path parameter",
                        "warn",
                    )
                )

    return errors


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

HISTORY_FILE = "diagnostics/tool-audit.jsonl"


def audit_log(
    runtime_dir: Path,
    iteration: int,
    calls: list[ToolCall],
    errors: list[ValidationError],
) -> Path:
    """Append an audit entry to tool-audit.jsonl.

    Returns the path to the audit file.
    """
    audit_path = runtime_dir / HISTORY_FILE
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    entry = {
        "timestamp": datetime.now(CST8).strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "iteration": iteration,
        "tool_calls": [c.to_dict() for c in calls],
        "validation_errors": [e.to_dict() for e in errors],
        "blocked": any(e.severity == "block" for e in errors),
    }

    with audit_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    return audit_path


def get_last_audit(runtime_dir: Path) -> dict[str, Any] | None:
    """Read the most recent audit entry."""
    audit_path = runtime_dir / HISTORY_FILE
    if not audit_path.exists():
        return None

    lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        return None

    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError:
        return None


def has_blocked_operations(runtime_dir: Path) -> bool:
    """Check if the last audit entry contains blocked operations."""
    last = get_last_audit(runtime_dir)
    if last is None:
        return False
    return bool(last.get("blocked"))
