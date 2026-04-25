# Skill Trigger Rules — Workspace

> Workspace-specific skill triggers. Skills defined in `.claude/skills/` have their routing rules here.
> User-level global triggers are in `~/.claude/rules/skill-triggers.md`.

| Scenario | Action | ❌ NOT when |
|----------|--------|------------|
| Wiki: new source in `wiki/sources/` | wiki-ingest `all` | User explicitly passing a specific filename (force re-ingest) |
| Wiki: lint via Ralph flow | wiki-lint runs automatically inside implement skill (pre-launch) + ralph.sh (post-story) | Standalone wiki-lint request without Ralph context |
| Domain question that wiki may cover | wiki-query (try first) | Question is about project config/code, not domain knowledge |
