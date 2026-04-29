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
    ROT --> Z_CLEAN[HEARTBEAT_OK]

    I -->|"Yes, audit"| REPORT["Report: issues table"]
    REPORT --> ROT2[Rotate log if needed]
    ROT2 --> Z_REPORT["Report: N issues found"]

    I -->|"Yes, fix"| FIX[Auto-fix fixable issues]
    FIX --> COMMIT["Commit: wiki: lint auto-fix"]
    COMMIT --> UNFIXED["Report: fixed + unfixable"]
    UNFIXED --> ROT3[Rotate log if needed]
    ROT3 --> Z_FIX["Report: N fixed, M need attention"]
```

## Instructions

### 1. Parse mode and run checks via CLI

Arguments: `$ARGUMENTS`

| Argument | Behavior |
|----------|----------|
| `audit` | Report only — no modifications (default) |
| `fix` | Auto-fix where safe, report unfixable issues |

Run the structural checks via the CLI:

```bash
# Audit mode (default)
python -m harness wiki lint --json

# Fix mode
python -m harness wiki lint --fix --json
```

This runs all 9 checks and returns structured JSON. Claude only needs to:
1. Parse the JSON output
2. Judge which issues are worth fixing (the CLI handles mechanical fixes with `--fix`)
3. For issues the CLI can't fix, decide on manual intervention

### 1b. Alternative: run checks via Python API

For programmatic access within skills:

```python
from harness.wiki.lint import run_lint, auto_fix
from pathlib import Path

issues = run_lint(Path("wiki"))
for issue in issues:
    if issue.severity != "pass":
        print(f"[{issue.severity}] {issue.name}: {issue.detail}")

# Auto-fix
fixable = [i for i in issues if i.fixable]
fixes = auto_fix(Path("wiki"), fixable)
```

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

#### Check 8: Log staleness

Verify that `wiki/log.md` has a recent entry (within 7 days). A stale log may indicate that ingest/lint/query operations are not being logged.

```bash
LATEST=$(grep "^## \[" wiki/log.md | tail -1)
```

- **No log.md + wiki has pages**: Severity **warn** — logging may be broken
- **No log.md + wiki is empty**: Severity **info** — expected
- **Latest entry > 7 days old + wiki has pages**: Severity **warn** — operations may not be logging
- **Recent entry found**: Severity **pass**
- Auto-fixable: **no** — flag for manual investigation

### 5. Report

Output a table from the JSON output:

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
| 8 | Log staleness | PASS/WARN/INFO | recent entry / stale / no log |

Summary: N issues (E errors, W warnings, I info)
```

### 6. Fix mode

The `--fix` flag auto-fixes checks 0, 1, 2, 5. For the remaining checks, Claude decides:

- **Check 3 (Stale pages)**: Flag for re-ingest with `/wiki-ingest <source>`
- **Check 4 (Broken crossrefs)**: Manually remove broken `related:` entries
- **Check 6 (Tag consistency)**: Normalize tags manually if needed
- **Check 7 (Unsourced pages)**: Warn only — page may be manually created
- **Check 8 (Log staleness)**: Flag for investigation

### 7. Rotate log

Use the Python wiki engine:

```python
from harness.wiki.log import rotate_log
rotate_log(Path("wiki/log.md"), max_entries=200)
```

### 8. Append to log

Use the Python wiki engine:

```python
from harness.wiki.log import append_log

append_log(
    Path("wiki/log.md"), "LINT",
    pages=[modified_pages], sources=[],
    summary=f"{mode} — {n} issues ({e} errors, {w} warnings, {i} info). Fixed: {f}.",
)
```

```markdown
## [LINT] — YYYY-MM-DD HH:MM UTC
- **Pages**: [pages modified in fix mode, or "none"]
- **Sources**: []
- **Summary**: <audit|fix> — N issues (E errors, W warnings, I info). Fixed: M.
```

### 9. Post-Lint Review

**a) Qualify** — ask:
- Are the same issues recurring across lint runs? → Note systemic problem in wiki/log.md
- Is the wiki growing healthily (entities + concepts balanced)? → Note if lopsided in wiki/log.md
- Did the index need rebuilding? → Note fragility in wiki/log.md
- Should the ingest skill be adjusted to prevent recurring issues? → Note suggestion in wiki/log.md

**b) Report** — end with:
- `HEARTBEAT_OK` (wiki healthy or audit-only)
- Full report (fix mode — what was fixed + what needs attention)

**c) Update wiki health overview** — if wiki exists and result is meaningful:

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
| Identity | `IDENTITY.md` | workspace |
