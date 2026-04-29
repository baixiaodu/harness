---
title: "Tool Audit System"
description: "Audit layer parsing tool-call XML from model output, validating against deny-list, and logging to JSONL"
type: concept
tags: [audit, tool, deny-list, validation, safety, constraints]
sources: [harness/data/workspace/.ralph/lib/tool_audit.py, harness/data/workspace/.ralph/lib/tool_schemas.py]
created: 2026-04-29
updated: 2026-04-29
related: [constraints-system.md, ralph-engine.md]
---

# Tool Audit System

Safety layer that inspects Claude's tool calls and model output for dangerous operations, blocking or warning as configured.

## How It Works

1. **Parse**: `parse_tool_calls()` extracts `<name>/<params>/<result_summary>` XML blocks from model output
2. **Validate**: `validate_tool_calls()` checks against deny-list patterns from `constraints.yaml`
3. **Log**: `audit_log()` appends to `diagnostics/tool-audit.jsonl`

## Built-in Deny List

Blocks by default (no config needed):
- `rm -rf .ralph`, `rm -rf .git`
- `git push --force`, `git reset --hard`
- `sudo`, `chmod 777`
- `curl | sh`, `wget | bash`
- Credential file access

## Dynamic Rules

Loaded from `constraints.yaml` → `audit_rules` section. Supports:
- Tool-level deny patterns (regex)
- Output-level checks (validate raw model output)
- Severity levels: `block` (prevent) or `warn` (log only)

## Tool Schemas

`tool_schemas.py` defines 7 canonical tools (Read, Edit, Write, Bash, Grep, Glob, Agent) with parameter schemas. These are injected into the prompt so the model knows what tools are available.

## CLI

`harness audit` displays the audit log with filters (`-n`, `--blocked-only`).

## See Also

- [Constraints System](constraints-system.md)
- [Ralph Engine Architecture](ralph-engine.md)

