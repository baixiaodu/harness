---
name: wiki-lint
description: |
  Health-check the wiki for structural issues. Detects index corruption,
  orphan pages, phantom entries, stale pages, broken cross-references,
  missing sources, tag inconsistencies, and unsourced pages. Optionally
  auto-fixes issues. Rotates log.md when it exceeds 200 entries.
  TRIGGER when: heartbeat (daily), "wiki lint", "check wiki health",
  or "wiki status".
argument-hint: "audit | fix"
---

# Wiki Lint

Health-check the wiki for structural issues and optionally auto-fix them.
Runs incrementally — only checks files changed since last lint when possible.

## Decision Flow

```mermaid
flowchart TD
    A["Parse argument: audit or fix"] --> B[Read wiki/index.md]
    B --> C["List wiki/pages/*.md"]
    C --> D["List wiki/sources/*"]
    D --> E{Incremental or full?<br>Check log.md for last lint}

    E -->|"Has prior lint"| F["git diff --name-only since last lint"]
    E -->|"No prior lint"| G[Full scan all pages]
    F --> H[Run 8 checks on changed set]
    G --> H

    H --> I{Issues found?}

    I -->|No| CLEAN["Report: wiki healthy, 0 issues"]
    CLEAN --> ROT[Rotate log if needed]
    ROT --> MEM_CLEAN[Memory Protocol]
    MEM_CLEAN --> Z_CLEAN[HEARTBEAT_OK]

    I -->|"Yes, audit"| REPORT["Report: issues table"]
    REPORT --> ROT2[Rotate log if needed]
    ROT2 --> MEM_REPORT[Memory Protocol]
    MEM_REPORT --> Z_REPORT["Report: N issues found"]

    I -->|"Yes, fix"| FIX[Auto-fix fixable issues]
    FIX --> COMMIT["Commit: wiki: lint auto-fix"]
    COMMIT --> UNFIXED["Report: fixed + unfixable"]
    UNFIXED --> ROT3[Rotate log if needed]
    ROT3 --> MEM_FIX[Memory Protocol]
    MEM_FIX --> Z_FIX["Report: N fixed, M need attention"]
```

## Instructions

### 1. Parse mode

Arguments: `$ARGUMENTS`

| Argument | Behavior |
|----------|----------|
| `audit` | Report only — no modifications (default) |
| `fix` | Auto-fix where safe, report unfixable issues |

If no argument, default to `audit`.

### 2. Gather state

```bash
# Index
cat wiki/index.md

# Pages on disk
ls wiki/pages/*.md 2>/dev/null

# Sources on disk
ls wiki/sources/* 2>/dev/null
```

Parse each page's YAML frontmatter for `title`, `type`, `tags`, `sources`, `updated`, `related`.

### 3. Determine scope (incremental vs full)

Search `wiki/log.md` for the most recent `[LINT]` entry:

```bash
grep "^\## \[LINT\]" wiki/log.md | tail -1
```

If found, extract the timestamp and run incremental lint:

```bash
git diff --name-only --since="<timestamp>" -- wiki/
```

Only lint changed files + their related pages. If no prior lint found, run a full scan of all pages.

### 4. Run checks

#### Check 0: Index integrity

Verify `wiki/index.md` exists and contains a valid markdown table with the expected columns (File, Title, Type, Tags, Sources, Updated).

- **Missing or malformed**: Severity **error**. Auto-fixable: **yes** — rebuild the entire index from `wiki/pages/` filesystem by reading each page's frontmatter.

#### Check 1: Orphan pages

Files in `wiki/pages/` not listed in `wiki/index.md` Pages table.

- Severity: **warn**. Auto-fixable: **yes** — add missing rows to the index by reading the orphan page's frontmatter.

#### Check 2: Phantom entries

Rows in `wiki/index.md` with no matching file in `wiki/pages/`.

- Severity: **error**. Auto-fixable: **yes** — remove phantom rows from the index.

#### Check 3: Stale pages

Compare each page's `updated` frontmatter date against its cited sources. For each source in the page's `sources:` array:

```bash
git log -1 --format='%ci' -- "wiki/sources/<source-filename>"
```

If any source was modified after the page's `updated` date, the page is stale.

- Severity: **warn**. Auto-fixable: **no** — flag for re-ingest with `/wiki-ingest <source>`.

#### Check 4: Broken cross-references

Check each page's `related:` frontmatter array. If a listed filename doesn't exist in `wiki/pages/`, it's broken.

- Severity: **error**. Auto-fixable: **yes** — remove broken entries from `related:` arrays.

#### Check 5: Missing sources

Check each page's `sources:` frontmatter array. If a listed filename doesn't exist in `wiki/sources/`, it's missing.

- Severity: **error**. Auto-fixable: **no** — warn only (source may have been intentionally removed or renamed).

#### Check 6: Tag inconsistency

Collect all tags across all pages. Detect near-duplicates:
- Case differences (`ML` vs `ml`)
- Hyphen vs space (`machine-learning` vs `machine learning`)
- Singular vs plural (`model` vs `models`)

- Severity: **info**. Auto-fixable: **yes** — normalize to the most common variant across all affected pages.

#### Check 7: Unsourced pages

Pages with `type` other than `synthesis` that have an empty `sources:` array.

- Severity: **warn**. Auto-fixable: **no** — warn only (page may have been manually created).

#### Check 8: Memory integration

Verify that `~/.claude/memory/today.md` contains a wiki operation entry (any `### WK` line) from today. This checks that the unified memory path is actually being written to. If broken, auto-fix re-establishes the link.

```bash
grep "^### WK" ~/.claude/memory/today.md 2>/dev/null | tail -3
```

- **No recent entry + wiki has pages**: Severity **warn** — memory fusion may be broken (ingest/lint/query aren't writing to today.md)
- **No recent entry + wiki is empty**: Severity **info** — expected, nothing to report yet
- **Recent entry found**: Severity **pass**
- Auto-fixable: **yes** — append a diagnostic `### WK` entry to `~/.claude/memory/today.md` to seed the pattern and re-establish the link:

```bash
PAGE_COUNT=$(ls -1 wiki/pages/*.md 2>/dev/null | wc -l | tr -d ' ')
{
  echo ""
  echo "### WK (~$(date +%H:%M)) [wiki-lint] auto-recovered memory link"
  echo "- **Action**: auto-fix: no WK entries found, wrote diagnostic entry"
  echo "- **Observation**: wiki has $PAGE_COUNT pages, memory link was missing — check ingest/write path"
} >> ~/.claude/memory/today.md
```

### 5. Report

Output a table:

```markdown
## Wiki Lint Report

| # | Check | Status | Detail |
|---|-------|--------|--------|
| 0 | Index integrity | PASS/FAIL | OK / rebuilt from N pages |
| 1 | Orphan pages | PASS/WARN | N pages not in index |
| 2 | Phantom entries | PASS/FAIL | N index entries without files |
| 3 | Stale pages | PASS/WARN | N pages older than sources |
| 4 | Broken cross-refs | PASS/FAIL | N broken related links |
| 5 | Missing sources | PASS/FAIL | N source refs to missing files |
| 6 | Tag consistency | PASS/INFO | N near-duplicate tag groups |
| 7 | Unsourced pages | PASS/WARN | N non-synthesis pages without sources |
| 8 | Memory integration | PASS/WARN/INFO | N entries / auto-fixed / empty wiki |

Summary: N issues (E errors, W warnings, I info)
```

### 6. Fix mode

For each fixable issue (checks 0, 1, 2, 4, 6, 8):
1. Apply the fix
2. Track what was changed

Commit:

```bash
git add wiki/
git commit -m "wiki: lint auto-fix — N issues resolved"
```

Report what was fixed and what still needs manual attention (checks 3, 5, 7).

### 7. Rotate log

Check `wiki/log.md` entry count:

```bash
grep -c "^## \[" wiki/log.md
```

If > 200, trim to last 200 entries (keep the file header + last 200 `##` blocks).

### 8. Append to log

```markdown
## [LINT] — YYYY-MM-DD HH:MM UTC
- **Pages**: [pages modified in fix mode, or "none"]
- **Sources**: []
- **Summary**: <audit|fix> — N issues (E errors, W warnings, I info). Fixed: M.
```

### 9. Memory Improvement Protocol

**a) Log** — append to unified daily memory (only when meaningful):

Only write to `~/.claude/memory/today.md` when issues were found or repairs were made.
**Skip writing for clean audits** (no issues) to keep today.md focused on actionable events.

When writing, follow today.md conventions:

```markdown
### WK (~HH:MM) [wiki-lint] N issues found
- **Action**: [N issues found, M fixed / wiki healthy / index rebuilt]
- **Observation**: [one sentence — recurring issues, wiki growth, health trend]
```

**b) Qualify** — ask:
- Are the same issues recurring across lint runs? → Note systemic problem
- Is the wiki growing healthily (entities + concepts balanced)? → Note if lopsided
- Did the index need rebuilding? → Note fragility
- Should the ingest skill be adjusted to prevent recurring issues? → Note suggestion

**c) Improve** — if qualification found something actionable:
- Append to workspace `MEMORY.md > Lessons Learned` for durable project-specific insights
- Only write non-obvious, counter-intuitive findings — routine clean lints do NOT update MEMORY.md

**d) Report** — end with:
- `HEARTBEAT_OK` (wiki healthy or audit-only)
- `HEARTBEAT_OK — memory updated` (learned something)
- Full report (fix mode — what was fixed + what needs attention)

**e) Update wiki health overview** — if wiki exists and result is meaningful:

Ensure `~/.claude/memory/projects.md` has a `## Wiki Health` section. Update or create it:

```markdown
## Wiki Health

| Workspace | Pages | Status | Last Lint | Issues |
|-----------|-------|--------|-----------|--------|
| `workspace/` | N | healthy / N issues | YYYY-MM-DD | E errors, W warnings |
```

Rules:
- Only update on meaningful changes (not routine clean audits)
- If wiki directory (`wiki/`) no longer exists: **remove** the workspace's row from the table (cleanup)
- If the row for this workspace already exists: **update** it in place (dedup), don't append duplicate rows
- This makes wiki status visible in the cross-project overview without reading wiki files

## Scaling Notes

When the wiki exceeds ~50 pages, consider splitting `wiki/index.md` into per-type shards:
- `wiki/index-entities.md`
- `wiki/index-concepts.md`
- `wiki/index-synthesis.md`

This reduces context consumption during `/wiki-query`. The lint skill would validate all shards; the ingest skill would update the correct shard based on page type.

## Reference

| Resource | Path | Scope |
|----------|------|-------|
| Wiki index | `wiki/index.md` | workspace |
| Wiki log | `wiki/log.md` | workspace |
| Source documents | `wiki/sources/` | workspace |
| Wiki pages | `wiki/pages/` | workspace |
| Wiki-lint heartbeat | `heartbeats/wiki-lint.md` | workspace |
| Identity | `IDENTITY.md` | workspace |
| Memory (Lessons Learned) | `MEMORY.md` | workspace |
| Daily Logs | `~/.claude/memory/today.md` | user-global |
