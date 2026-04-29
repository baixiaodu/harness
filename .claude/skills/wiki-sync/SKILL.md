---
name: wiki-sync
description: |
  Synchronize harness code changes with the harness wiki (wiki/ directory).
  Push mode (code→wiki): detect code changes, classify significance,
  create/update wiki pages with change summaries.
  Pull mode (wiki→code): given current task context, find and summarize
  relevant wiki pages.
  TRIGGER when: after committing changes to harness, before starting work
  on a task, "wiki sync", "sync wiki", "update wiki from code",
  or "read wiki for context".
argument-hint: "[push|pull] [--story <id>] [--files <paths>]"
---

# Wiki Sync (Harness Project)

Synchronize harness codebase changes with `wiki/` knowledge base.
Single scope — always targets the harness wiki at `./wiki/`.

## Decision Flow

```mermaid
flowchart TD
    A[Parse $ARGUMENTS] --> B{Mode?}
    B -->|push| P[Push: Code → Wiki]
    B -->|pull| L[Pull: Wiki → Code]
    B -->|""| P
    P --> L
    P --> P1[git diff since last SYNC]
    P1 --> P2[Classify: ARCH/BEHAVIOR/MINOR]
    P2 --> P3{ARCH or BEHAVIOR?}
    P3 -->|yes| P4[Create/update wiki pages]
    P3 -->|no| P5[Log SKIP + stop push]
    P4 --> P6[Update index + log SYNC entry]
    P6 --> P7[Run wiki-lint audit]
    P7 --> P8[git commit wiki/]
    L --> L1[Resolve current task context]
    L1 --> L2[Read wiki/index.md]
    L2 --> L3[Match relevant pages by title+tags]
    L3 --> L4[Read + summarize top 5 pages]
    P5 --> DONE
    P8 --> DONE
    L4 --> DONE
    DONE[Report results]
```

---

## Push Mode: Code → Wiki

### 1. Detect Code Changes

Find what changed since the last wiki sync.

```bash
# Find last SYNC date from wiki/log.md
LAST_SYNC=$(grep "^## \[SYNC\]" wiki/log.md | tail -1 | grep -oP '\d{4}-\d{2}-\d{2}' || echo "")

if [ -n "$LAST_SYNC" ]; then
    git log --since="$LAST_SYNC" --name-only --pretty=format: -- . | sort -u | grep -v '^$'
else
    # No prior sync — check last 10 commits
    git diff --name-only HEAD~10 HEAD 2>/dev/null
fi
```

If `--files <paths>` provided, filter to only those files.

Guard: if `wiki/` directory doesn't exist, output `SKIP: no wiki/ directory` and stop.

### 2. Classify Changes

For each changed file:

| Category | Criteria | Action |
|----------|----------|--------|
| **ARCHITECTURE** | New file, deleted file, renamed, new module directory, schema/interface change, new dependency | Create new page or major section |
| **BEHAVIOR** | Function logic change, API change, data flow change, bug fix with root cause | Update existing page |
| **MINOR** | Formatting, comments, test-only, docs, config tweaks, version bumps | No page change |

Quick classification rules:
- `git status --short`: `??` or `D` prefix → ARCHITECTURE
- Paths matching `*/models/*`, `*/schema/*`, `*/types/*`, `*/interface/*` → ARCHITECTURE
- Paths matching `*/test/*`, `*.test.*`, `*.spec.*`, `*.md`, `*.txt` → MINOR
- Otherwise: read diff. >20 lines of logic change → BEHAVIOR, else MINOR

Count totals: `ARCH=<n> BEH=<n> MINOR=<n>`. If ARCH+BEH = 0, go to Step 5 (log SKIP).

### 3. Create/Update Wiki Pages

Read `wiki/index.md` to find existing pages related to changed modules.

Match strategy: extract module keywords from file paths (e.g., `harness/overseer.py` → `overseer`, `harness/data/workspace/.ralph/lib/state.py` → `state, session-state`), then match against page titles and tags.

**UPDATE existing page:**
- Read the page
- Find or add `## Recent Changes` section (keep last 10 entries):
  ```markdown
  - **YYYY-MM-DD**: <1-line summary> [Source: code-diff]
  ```
- Update frontmatter `updated:` field
- Add `code-diff` to `sources:` if not present

**CREATE new page:**
- Write `wiki/pages/<module-name>.md`:
  ```yaml
  ---
  title: "<Module Name>"
  description: "<One-line summary from reading the code>"
  type: entity
  tags: [<inferred from file path and imports>]
  sources: [code-diff]
  created: YYYY-MM-DD
  updated: YYYY-MM-DD
  related: []
  ---
  ```
- Body: title, 2-3 sentence summary, `## Key Points` from the diff

**After all pages updated:**
- Update `wiki/index.md`: add rows for new pages, update `Updated` column, recalculate `## Statistics`

### 4. Log and Lint

Append to `wiki/log.md`:

```markdown
## [SYNC] — YYYY-MM-DD HH:MM UTC
- **Mode**: push
- **Pages**: [comma-separated filenames, or "none"]
- **Sources**: code-diff
- **Scope**: harness
- **Trigger**: manual
- **Summary**: Created N pages, updated M from X changes (A arch, B behavior, C minor).
```

Or if no significant changes:

```markdown
## [SYNC] — YYYY-MM-DD HH:MM UTC
- **Mode**: push
- **Pages**: none
- **Sources**: code-diff
- **Scope**: harness
- **Trigger**: manual
- **Summary**: SKIP — no significant changes (X minor).
```

Run `/wiki-lint audit` to verify structural integrity.

Commit: `git add wiki/ && git commit -m "wiki: sync push — <summary>"`

---

## Pull Mode: Wiki → Code

### 5. Resolve Task Context

Determine what the current task is about.

**Priority:**
1. `--story <id>`: extract title/keywords from the argument
2. `--files <paths>`: extract module keywords from file paths
3. Default: infer from the current conversation context (what are we working on?)

Extract 3-5 keywords. Example: "session state timeout recovery" from "fix session timeout recovery logic".

If no context available, output `SKIP: no task context` and stop.

### 6. Find Relevant Pages

Read `wiki/index.md`. Match keywords against:
- **Titles**: substring/fuzzy match (e.g., "state" matches "Ralph Engine Architecture" which discusses state)
- **Tags**: exact or substring match

Score: title match = 3, tag match = 2. Select top 5 pages.

If 0 matches → `No relevant wiki pages for: <keywords>`. Stop.

### 7. Read and Summarize

Read each matched page. Output structured markdown (under 200 tokens):

```markdown
## Wiki Context: <keywords>

- **<Page Title>**: <key point>; <key point>
  Related: [<related pages>]

---

Pages: N | Run `/wiki-query <keywords>` for deeper search
```

**Do NOT write any files.** Pull mode is read-only.

---

## Report

After both modes complete:

```
Push: created N, updated M pages (A arch, B behavior, C minor) | wiki-lint: healthy
Pull: summarized N pages for: <keywords>
```

## Guard Rails

- **Boundary**: writes ONLY to `wiki/`. Never touch MEMORY.md, today.md, projects.md.
- **Idempotent**: repeated push with no new changes → SKIP entry, no duplicates.
- **No conflict**: uses `sources: [code-diff]`, distinct from wiki-ingest's source-document citations.
- **Graceful**: missing wiki/index.md → pull returns empty; missing wiki/ → push logs SKIP.
