# Step 9.5: PRD Summary → Wiki

Record the finalized PRD summary into the wiki knowledge base before launching Ralph.
This closes the knowledge feedback loop: PRD → wiki → universal-plan Step 1.5 → better plans.

## Prerequisites

- Step 8 (Critic) completed — PRD is frozen
- Step 9 (CLAUDE.md verify) passed — environment confirmed
- `$PRD_FILE` is set and valid (`.ralph/projects/$PROJECT_NAME/state/prd.json`)

## When to Skip

| Condition | Action |
|-----------|--------|
| No `wiki/` directory in workspace root | Skip entirely, log `[implement] No wiki/ — skip PRD→wiki` |
| `$PRD_FILE` empty or missing | Skip (should never happen after Step 8) |
| Manifest mode + Phase 1 PRD already ingested | wiki-ingest dedup guard handles this automatically |
| User says "skip wiki" / "不记录wiki" | Skip, respect user intent |

## Step 9.5a: Determine Phase Number

```bash
# Prefer project-level wiki, fallback to workspace-level
WIKI_DIR="${PROJECT_DIR:+$PROJECT_DIR/wiki}"
[ ! -d "$WIKI_DIR" ] && WIKI_DIR="$WORKSPACE_ROOT/wiki"
[ -d "$WIKI_DIR" ] || { echo "[implement] No wiki/ — skip PRD→wiki"; exit 0; }

# Determine current phase number
if [ "$MODE" = "multi" ] && [ -n "$MANIFEST_FILE" ]; then
  PHASE_NUM=$(jq -r '.currentPhase // 1' "$MANIFEST_FILE")
else
  PHASE_NUM=1
fi
```

## Step 9.5b: Generate PRD Summary (Claude Operation)

Read `$PRD_FILE` and generate a structured summary to `wiki/sources/<project>-phase-<N>-prd-summary.md`.

**Template:**

```markdown
# PRD Summary: {project_name} Phase {phase_num}

> Source: .ralph/projects/{project_name}/state/prd.json
> Date: {YYYY-MM-DD}
> Mode: {single|multi-phase}

## Overview

{prd.overview — 2-3 sentences describing what this phase builds}

## User Stories

| ID | Title | Priority |
|----|-------|----------|
| US-001 | {title} | P0 |
| US-002 | {title} | P1 |
| ... | ... | ... |

## Key Decisions

- {architecture choices inferred from acceptance criteria}
- {tech stack decisions}
- {data model choices}

## Tech Context

- Framework: {from IDENTITY.md or project detection}
- Language: {primary language}
- Database: {if applicable}
```

**Extraction rules:**
1. Overview: from `prd.json`'s top-level `overview` or `description` field
2. Stories: extract `id`, `title`, `priority` from each `userStories[]` entry
3. Key Decisions: infer from acceptance criteria patterns:
   - "Create X model/schema" → data model decision
   - "Implement Y endpoint" → API architecture decision
   - "Set up Z service" → infrastructure decision
4. Tech Context: read `projects/$PROJECT_NAME/IDENTITY.md` for stack info
5. Keep summary under 100 lines — this is a digest, not a copy

**Write to:**

```bash
SUMMARY_FILE="$WIKI_DIR/sources/${PROJECT_NAME}-phase-${PHASE_NUM}-prd-summary.md"
```

## Step 9.5c: Invoke Wiki-Ingest

```
/wiki-ingest ${PROJECT_NAME}-phase-${PHASE_NUM}-prd-summary.md
```

wiki-ingest will:
1. Parse the summary document
2. Extract entities (stories, features) and concepts (architecture patterns)
3. Create or update wiki pages in `wiki/pages/`
4. Update `wiki/index.md`
5. Append to `wiki/log.md`

**Dedup safety:** wiki-ingest checks if the source filename is already cited in
existing pages' frontmatter `sources:` field. If already cited, it skips — making
this step idempotent for repeated implement runs on the same phase.

## Step 9.5d: Report

```bash
if [ -f "$SUMMARY_FILE" ]; then
  echo "[implement] PRD summary recorded: $SUMMARY_FILE"
  echo "[implement] Phase $PHASE_NUM: $STORY_COUNT stories → wiki"
else
  echo "[implement] WARN: PRD summary was not created (non-blocking)"
fi
```

## Degradation Matrix

| Failure | Severity | Action |
|---------|----------|--------|
| wiki/ directory missing | Skip | No wiki infrastructure, proceed to Step 10 |
| Summary write fails | Warn | Log warning, proceed — do NOT block launch |
| wiki-ingest fails | Warn | Log warning, proceed — wiki-lint (Step 10) will report issues |
| wiki-ingest dedup (already exists) | Info | Log "already ingested", proceed |
| PRD_FILE unreadable | Skip | Should never happen (Step 8 validated), but skip gracefully |

**Never block Ralph launch due to wiki recording failure.** Wiki is a sideband
knowledge store — implementation execution takes priority.

## Multi-Phase Behavior

| Phase | Source File | Behavior |
|-------|-------------|----------|
| Phase 1 | `wiki/sources/<name>-phase-1-prd-summary.md` | Create + ingest |
| Phase 2 | `wiki/sources/<name>-phase-2-prd-summary.md` | Create + ingest |
| Phase N | `wiki/sources/<name>-phase-N-prd-summary.md` | Create + ingest |

Each phase gets its own summary file. wiki-ingest's dedup works per-source-file,
so Phase 2's summary (different filename) is always processed even if Phase 1
was already ingested.

**Phase transitions inside ralph-phases.sh** now auto-generate PRD source files
via `harness wiki prd-source`. After each phase completes (or fails-forward),
ralph-phases.sh calls the Python CLI to extract PRD metadata into
`wiki/sources/<project>-phase-N-prd-summary.md`. These source files are then
available for `/wiki-ingest all` to process on the next implement invocation
or heartbeat cycle.

The Step 9.5 wiki record (before Ralph launch) and the ralph-phases.sh
auto-generation are complementary:
- Step 9.5 generates + ingests Phase 1 PRD before Ralph starts
- ralph-phases.sh generates Phase 2+ PRD sources after each phase completes
- `/wiki-ingest all` processes any unprocessed sources on next invocation
