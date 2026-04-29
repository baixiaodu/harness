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

## Automation Mode

This skill can be triggered automatically by project-level trigger rules
(`.claude/rules/skill-triggers.md`):
- **Post-commit**: After code is committed, push mode fires automatically
- **Task start**: When beginning a task, pull mode fires to inject wiki context

When auto-triggered (no explicit user request), execute without asking questions.
Skip if only docs/comments/wiki files changed, or if user says "skip wiki".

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

### 1. Detect Code Changes (via CLI)

```bash
# Detect and classify changes since last sync
python -m harness wiki sync push --json

# Or specify a ref
python -m harness wiki sync push --json --since HEAD~5
```

Returns JSON with classified changes and current commit hash:
```json
{"_commit": "abc1234", "changes": [{"path": "src/auth.py", "category": "BEHAVIOR", "status": "modified", "insertions": 20, "deletions": 5}]}
```

Save the `_commit` value for the log entry (Step 4).

If `--files <paths>` provided, filter to only those files.

Guard: if `wiki/` directory doesn't exist, output `SKIP: no wiki/ directory` and stop.

### 2. Review Classified Changes

The CLI already classifies changes. Claude reviews the output:

| Category | Action |
|----------|--------|
| **ARCHITECTURE** | Create new page or major section |
| **BEHAVIOR** | Update existing page |
| **MINOR** | No page change |

Quick classification rules:
- `git status --short`: `??` or `D` prefix → ARCHITECTURE
- Paths matching `*/models/*`, `*/schema/*`, `*/types/*`, `*/interface/*` → ARCHITECTURE
- Paths matching `*/test/*`, `*.test.*`, `*.spec.*`, `*.md`, `*.txt` → MINOR
- Otherwise: read diff. >20 lines of logic change → BEHAVIOR, else MINOR

Count totals: `ARCH=<n> BEH=<n> MINOR=<n>`. If ARCH+BEH = 0, go to Step 5 (log SKIP).

### 3. Create/Update Wiki Pages

Use the Python wiki engine for matching and writing:

```python
from harness.wiki.sync import match_pages_to_changes
from harness.wiki.index import parse_index

entries, _ = parse_index(Path("wiki/index.md"))
matches = match_pages_to_changes(entries, changes)
# Returns: {"page.md": ["changed/file.py", ...]}
```

**UPDATE existing page:**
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

```python
from harness.wiki.log import append_log

append_log(
    log_path, "SYNC",
    pages=[page_filenames], sources=["code-diff"],
    summary="Created N pages, updated M from X changes (A arch, B behavior, C minor)",
    commit=commit_hash,  # from the _commit field in push JSON output
)
```

Or if no significant changes:

```python
append_log(
    log_path, "SYNC",
    pages=[], sources=["code-diff"],
    summary="SKIP — no significant changes (X minor)",
    commit=commit_hash,
)
```

Run `/wiki-lint audit` to verify structural integrity.

Commit: `git add wiki/ && git commit -m "wiki: sync push — <summary>"`

---

## Pull Mode: Wiki → Code

### 5. Find Relevant Pages (via CLI)

**Keyword extraction** (when auto-triggered, derive keywords from):
1. Task description or conversation context (primary)
2. Current git branch name (e.g., `feat/auth-flow` → "auth", "flow")
3. Recently modified files: `git diff --name-only HEAD~3`
4. Project module names from the file paths

Extract 3-5 keywords, then run:

```bash
python -m harness wiki sync pull --keywords "state recovery" --json --top 5
```

Returns JSON with scored page matches:
```json
[{"filename": "ralph-engine.md", "title": "Ralph Engine", "score": 5.2, "tags": ["state", "recovery"]}]
```

Or use the Python API for programmatic access:

```python
from harness.wiki.sync import pull_relevant_pages

results = pull_relevant_pages(Path("wiki/index.md"), ["state", "recovery"], top_n=5)
```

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
