---
name: wiki-query
description: |
  Search the wiki and synthesize answers from existing pages. Reads
  wiki/index.md to find relevant pages, reads matching pages, produces
  a cited answer. Optionally files the answer back as a new synthesis page.
  Supports two scopes: project wiki (workspace/wiki/) and harness wiki
  (harness-root/wiki/). Default searches both.
  TRIGGER when: asked to search the wiki, "wiki query", "wiki search",
  "what does the wiki say about", or "find in wiki".
argument-hint: "<question or search terms> [--harness|--project]"
---

# Wiki Query

Search the wiki knowledge base and synthesize answers from existing pages.
When a query produces novel cross-cutting insight, file it back as a
synthesis page so the knowledge compounds.

## Decision Flow

```mermaid
flowchart TD
    A[Parse query from arguments] --> B[Read wiki/index.md]
    B --> C{Wiki has pages?}

    C -->|No| EMPTY["Report: wiki empty — ingest sources first"]
    EMPTY --> MEM_EMPTY[Memory Protocol]
    MEM_EMPTY --> Z_EMPTY[Done]

    C -->|Yes| D[Match query against titles, tags, types]
    D --> E{Relevant pages found?}

    E -->|No| MISS["Report: no matching pages"]
    MISS --> MEM_MISS[Memory Protocol]
    MEM_MISS --> Z_MISS[Done]

    E -->|Yes| F["Read matched pages (up to 10)"]
    F --> G[Synthesize answer with citations]
    G --> H{File-back criteria met?<br>3+ pages AND novel AND durable}

    H -->|Yes| I[Create synthesis page]
    I --> J[Update wiki/index.md + wiki/log.md]
    J --> K["Commit: wiki: synthesis page-name"]
    K --> MEM_OP[Memory Protocol]
    MEM_OP --> Z_OP["Report: answer + new synthesis page"]

    H -->|No| L[Append to wiki/log.md]
    L --> MEM_NOFILE[Memory Protocol]
    MEM_NOFILE --> Z_NOFILE["Report: answer only"]
```

## Instructions

### 1. Parse query and scope

`$ARGUMENTS` is the question or search terms, optionally followed by `--harness` or `--project`.

| Flag | Scope | Wiki location |
|------|-------|---------------|
| (none) | Both | workspace `wiki/` + harness root `wiki/` |
| `--project` | Project only | `wiki/` in workspace |
| `--harness` | Harness only | `wiki/` in harness project root |

If empty query, ask the user what they want to search for.

### 2. Read index(es)

Read `wiki/index.md` for the selected scope(s). If searching both, read each index separately and merge results.

If both indexes are empty:

```
Wiki is empty. Add source documents to wiki/sources/ and run /wiki-ingest.
```

Then done.

### 3. Find relevant pages

Use the CLI for keyword matching:

```bash
python -m harness wiki sync pull --keywords "<extracted keywords>" --json --top 10
```

Or use the Python API:

```python
from harness.wiki.sync import pull_relevant_pages

results = pull_relevant_pages(index_path, keywords, top_n=10)
```

The matching algorithm scores:
- **Title match**: +3.0 per keyword match
- **Tag match**: +2.0 per keyword match
- **Source match**: +1.0 per keyword match
- **Type boost**: entity x1.1, synthesis x0.9

If fewer than 3 matches, also check page filenames for keyword overlap.

### 4. Read matched pages

Read each matched page from `wiki/pages/` in the appropriate scope. Extract:
- Key points and their source citations
- Context sections (relationships to other pages)
- The `related:` frontmatter for additional leads

If a `related:` page looks relevant but wasn't in the initial match set, read it too (one hop only).

### 5. Synthesize answer

Produce a clear answer that:
1. Directly addresses the query
2. Cites specific pages as `[Page: page-filename.md]`
3. Notes contradictions between pages (if any)
4. Notes gaps — what the wiki doesn't cover yet
5. Suggests related pages the user might also want to read

### 6. Evaluate file-back criteria

Ask three questions:
1. Does this answer synthesize information from **3 or more** existing pages?
2. Does the synthesis produce a **novel insight** not already captured by an existing page?
3. Is the insight **durable** — would it be useful for future queries, not just this one?

All three must be **yes** to file back. If any is no, skip to step 8.

### 7. Create synthesis page

Write `wiki/pages/<kebab-case-title>.md`:

```markdown
---
title: "<Synthesis Title>"
description: "<One-line summary of the cross-cutting insight>"
type: synthesis
tags: [tag1, tag2]
sources: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
related: [page-a.md, page-b.md, page-c.md]
---

# <Title>

<Summary of the synthesis — what it connects and why it matters>

## Analysis

<The synthesized insight, structured by theme or argument>

## Contributing Pages

- [Page A Title](page-a.md) — what it contributed
- [Page B Title](page-b.md) — what it contributed
- [Page C Title](page-c.md) — what it contributed

## Open Questions

- <Gaps or contradictions that emerged from this synthesis>
```

Rules:
- `type: synthesis` — distinguishes from entity/concept pages
- `sources: []` — synthesis pages cite other wiki pages, not raw sources
- `related:` lists all pages that contributed to the synthesis
- Update `wiki/index.md` — add new row, update Statistics
- Append to `wiki/log.md`
- Commit: `git add wiki/ && git commit -m "wiki: synthesis <page-name>"`

### 8. Log query (no file-back)

Append to `wiki/log.md`:

```markdown
## [QUERY] — YYYY-MM-DD HH:MM UTC
- **Pages**: [pages read]
- **Sources**: []
- **Summary**: Queried "<terms>", read N pages, answered from M
```

### 9. Post-Query Review

**a) Qualify** — ask:
- Did the query reveal a gap in wiki coverage? → Note missing topic in wiki/log.md
- Did contradictions appear between pages? → Flag for lint in wiki/log.md
- Was the file-back decision borderline? → Note reasoning in wiki/log.md
- Did the index help or was it insufficient? → Note if index needs restructuring in wiki/log.md

**b) Report** — end with:
- Answer text (always)
- If filed back: "Filed as synthesis page: wiki/pages/<name>.md"
- `HEARTBEAT_OK` (if run from heartbeat context)

## Reference

| Resource | Path | Scope |
|----------|------|-------|
| Wiki index | `wiki/index.md` | workspace |
| Wiki log | `wiki/log.md` | workspace |
| Source documents | `wiki/sources/` | workspace |
| Wiki pages | `wiki/pages/` | workspace |
| Identity | `IDENTITY.md` | workspace |
