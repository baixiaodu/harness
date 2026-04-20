# Security & Permissions

## Tool Permission Matrix

All tool calls during planning and execution must respect this permission model:

| Tool Category | Read-Only | Write | Execute | Requires Confirmation |
|---------------|-----------|-------|---------|----------------------|
| **File Read** (Read, Glob, Grep) | ✅ Always | — | — | No |
| **File Write** (Write, Edit) | — | ✅ With scope | — | Yes, if outside `projects/$PROJECT_NAME/` |
| **Shell** (Bash) | ✅ Read-only cmds | — | ✅ Scoped | Yes, if destructive or network |
| **Git** (Bash with git) | ✅ Status, log, diff | ✅ Commit, branch | — | Yes, if push/force |
| **Network** (WebFetch, WebSearch) | ✅ | — | — | No (read-only) |
| **Agent Spawn** (Agent) | — | — | ✅ Scoped | Yes, always |
| **Project Config** (settings.json) | ✅ | ✅ Project only | — | Yes |

**Scope rules:**
- **Read**: Any file in workspace
- **Write**: Only within `projects/$PROJECT_NAME/` (NEVER `~/`, `/etc/`, system paths)
- **Execute**: Only safe commands (no `rm -rf /`, `curl | bash`, `eval`)
- **Network**: Only to known-safe endpoints (no internal IPs without allowlist)

## Sensitive Operation Confirmation

The following operations ALWAYS require explicit user confirmation, regardless of permission settings:

1. **Destructive file operations**: `rm -rf`, `truncate`, overwrite without backup
2. **Git force operations**: `push --force`, `reset --hard`, `clean -f`
3. **Network egress**: Requests to non-HTTPS URLs, internal network IPs
4. **Credential exposure**: Any write to files containing API keys, tokens, passwords
5. **System modification**: Changes to `~/.ssh/`, `~/.aws/`, `/etc/hosts`, shell profiles
6. **Multi-agent dispatch**: Spawning more than 3 parallel agents
7. **Database mutations**: `DROP`, `TRUNCATE`, `DELETE` without WHERE

**Confirmation format:**
```
⚠️ Sensitive operation detected: [description]
Impact: [what will happen]
Scope: [affected files/systems]
Proceed? (yes/no)
```

## Planning Phase Security

This skill (`universal-plan`) is **planning-only** and therefore:
- ✅ Can read any file (needed for context discovery)
- ✅ Can list directory contents
- ❌ Must NOT write files (except plan output to stdout)
- ❌ Must NOT execute shell commands (except read-only `ls`, `find`, `grep`)
- ❌ Must NOT spawn agents

**Violation pattern detection:**
If the model attempts to write files or spawn agents during planning:
1. Halt the operation
2. Log violation to `projects/$PROJECT_NAME/memory/security-violations.md`
3. Inform user: "Planning phase attempted execution. Restarting in planning mode."
