---
title: "Skill Manager"
description: "Detects and resolves conflicts between project-level harness skills and user-level Claude Code skills"
type: concept
tags: [skill, conflict, detection, backup, restore, claude-code]
sources: [harness/skill_manager.py]
created: 2026-04-29
updated: 2026-04-29
related: [harness-cli.md]
---

# Skill Manager

Manages the conflict boundary between harness project skills and user-installed Claude Code skills.

## Problem

Claude Code selects skills by description matching, not load order. A broadly-described user skill can "steal" invocations meant for a harness skill (e.g., a user skill matching "plan" could intercept `/universal-plan`).

## Solution

1. **Detect conflicts**: `_is_conflicting()` checks exact name match or trigger-phrase overlap using `_DOMAIN_TRIGGERS` — a dictionary mapping each harness skill to its domain-specific trigger phrases (bilingual English/Chinese).
2. **Backup conflicting skills**: Moves conflicting user skills to `~/.claude/skills/.harness-backup/`.
3. **Restore on cleanup**: `restore_skills()` moves backed-up skills back.

## Key Functions

- `detect_conflicts()` → `ConflictReport` with pairs of conflicting harness/user skills
- `backup_conflicting_skills()` → moves user skills, supports `dry_run`
- `restore_skills()` → restores all backed-up skills
- `format_conflict_report()` → human-readable report

## Architecture Role

Invoked by `harness doctor` and `harness bootstrap`. Runs during workspace initialization to ensure project-level skills take precedence.

## See Also

- [Harness CLI Commands & Workspace](harness-cli.md)

