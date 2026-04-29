# Skill Trigger Rules — Harness Project

> Project-specific triggers for the harness wiki automation.
> Complements the global rules at `~/.claude/rules/skill-triggers.md`.

| Scenario | Action | NOT when |
|----------|--------|----------|
| Git commit completed (detected by commit hash in tool output) | `/wiki-sync push` | Only docs/comments/wiki files changed; mid-feature WIP commit; user says "skip wiki" |
| Starting a new task or conversation turn about code | `/wiki-sync pull` with keywords from task context | Quick one-off question; pure exploration; user says "no wiki" |
