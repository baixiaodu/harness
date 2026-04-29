---
name: wiki-ingest
description: |
  Process source documents into structured wiki pages. Reads raw files from
  wiki/sources/, extracts entities and concepts, creates or updates wiki pages
  in wiki/pages/, updates wiki/index.md, and appends to wiki/log.md.
  TRIGGER when: new files added to wiki/sources/, asked to ingest/process
  a document, "wiki ingest", or "add to wiki".
argument-hint: "<filename in wiki/sources/> or 'all' for unprocessed sources"
---

# Wiki Ingest

Process source documents into structured, interlinked wiki pages. Each source
is read once and its knowledge compiled into entity and concept pages that
accumulate over time.

## Decision Flow

```mermaid
flowchart TD
    A["Parse argument: filename or 'all'"] --> B{Source file exists?}
    B -->|No| SKIP["Log: SKIP — source not found"]
    SKIP --> MEM_SKIP[Memory Protocol]
    MEM_SKIP --> Z_SKIP[HEARTBEAT_OK]

    B -->|Yes| C{Already ingested?<br>Source cited in existing pages}
    C -->|Yes| DUP["Log: SKIP — source already ingested"]
    DUP --> MEM_DUP[Memory Protocol]
    MEM_DUP --> Z_DUP[HEARTBEAT_OK]

    C -->|No| D[Read source document]
    D --> E[Identify entities, concepts, themes]
    E --> F[Read wiki/index.md]
    F --> G{Pages exist for topics?}

    G -->|Some exist| H[Read existing pages, merge new info]
    G -->|None exist| I[Create new pages from scratch]
    H --> J[Write updated pages to wiki/pages/]
    I --> J

    J --> K[Update wiki/index.md — add/update rows]
    K --> L[Append to wiki/log.md]
    L --> M["Commit: wiki: ingest source-name"]
    M --> MEM_OP[Memory Protocol]
    MEM_OP --> Z_OP["Report: pages created/updated"]
```

## Instructions

### 0. Initialize wiki (if needed)

If `wiki/` directory doesn't exist:

```bash
python -m harness wiki init
```

### 1. Parse target

Arguments: `$ARGUMENTS`

| Argument | Behavior |
|----------|----------|
| `<filename>` | Ingest specific file from `wiki/sources/` |
| `all` | Find all unprocessed sources (not yet cited in any page's frontmatter) |
| *(none)* | Default to `all` |

### 2. Guard: source exists

```bash
ls wiki/sources/<filename>
```

If not found, log `[wiki-ingest] SKIP: source not found — <filename>`, then Memory Protocol, `HEARTBEAT_OK`.

### 3. Guard: dedup check

For each target source, scan existing wiki pages for citations:

```bash
grep -rl "<filename>" wiki/pages/ 2>/dev/null
```

If the source is already cited in the `sources:` frontmatter of existing pages, log `[wiki-ingest] SKIP: <filename> already ingested`, then Memory Protocol, `HEARTBEAT_OK`.

To re-ingest a source (force update), the user must explicitly pass the filename — `all` mode skips already-ingested sources.

### 4. Read the source document

Read the full content. Identify the document type from content structure:
- Article (headings, paragraphs, links)
- Paper (abstract, sections, references)
- Transcript (speaker labels, timestamps)
- Notes (bullets, fragments)
- Data (tables, JSON, CSV)

### 5. Extract topics

Identify from the source:
- **Entities**: people, organizations, projects, tools, products, repos
- **Concepts**: ideas, frameworks, methodologies, patterns, techniques
- **Themes**: cross-cutting connections to existing wiki content

Each topic becomes a candidate page. Reuse existing tags from `wiki/index.md` when possible to avoid tag proliferation.

### 6. Check existing pages

Read `wiki/index.md`. For each candidate topic, check if a page already exists (match by title, case-insensitive). Classify each as:
- **CREATE** — new page needed
- **UPDATE** — existing page needs new info from this source

### 7. Create new pages

For each CREATE candidate, use the Python wiki engine:

```python
from harness.wiki.page import PageFrontmatter, create_page
from harness.wiki.index import add_entry, IndexEntry

fm = PageFrontmatter(
    title="<Entity or Concept Name>",
    description="<One-line summary>",
    type="entity",  # or "concept"
    tags=["tag1", "tag2"],
    sources=["source-filename.md"],
    related=["other-page.md"],
)
page_path = create_page(pages_dir, "<kebab-case-title>", fm, body_markdown)

# Add to index
entry = IndexEntry(
    filename=page_path.name,
    title=fm.title,
    type=fm.type,
    tags=fm.tags,
    sources=fm.sources,
    updated=fm.updated,
)
add_entry(index_path, entry)
```

Body template:
```markdown
# <Title>

<2-3 sentence summary>

## Key Points

- Point 1 [Source: source-filename.md]
- Point 2 [Source: source-filename.md]

## Context

<How this entity/concept relates to other wiki pages>

## See Also

- [Related Page Title](related-page.md)
```

Rules:
- `title` and `description` are required (Fumadocs-compatible)
- `type` is `entity` or `concept` (never `synthesis` — that's for query file-back)
- `tags` reuse existing tags from the index; add new tags sparingly
- `sources` lists the source filename(s) this page was derived from
- `related` links to other wiki pages by filename
- Body uses standard markdown links, not `[[wikilinks]]`
- Citations inline as `[Source: filename.md]`

### 8. Update existing pages

For each UPDATE candidate, use the Python wiki engine:

```python
from harness.wiki.page import parse_page, update_frontmatter

# Read existing page
fm, body = parse_page(page_path)

# Update frontmatter (add source, update date)
update_frontmatter(page_path, sources=fm.sources + ["new-source.md"])

# Body updates: read, modify, write_page
fm, body = parse_page(page_path)
updated_body = body + "\n\n- New point [Source: new-source.md]\n"
write_page(page_path, fm, updated_body)
```

Rules:
1. Do NOT remove existing content — only add or refine
2. Add new key points with source citations
3. Add the new source to the `sources:` frontmatter array
4. Update the `updated:` date
5. Add new `related:` entries if the source reveals connections

### 9. Update index

Use the Python wiki engine to update the index:

```python
from harness.wiki.index import update_entry, rebuild_index

# For each page updated:
update_entry(index_path, filename, updated=new_date, sources=new_sources)

# Or rebuild the entire index from filesystem:
rebuild_index(pages_dir, index_path)
```

### 10. Append to log

Use the Python wiki engine:

```python
from harness.wiki.log import append_log

append_log(
    log_path, "INGEST",
    pages=[page_filenames],
    sources=[source_filenames],
    summary=f"Ingested {source}, created N new pages, updated M existing pages",
)
```

Log entry format:

```markdown
## [INGEST] — YYYY-MM-DD HH:MM UTC
- **Pages**: [comma-separated page filenames]
- **Sources**: [source filename(s)]
- **Summary**: Ingested <source>, created N new pages, updated M existing pages
```

### 11. Commit

```bash
git add wiki/
git commit -m "wiki: ingest <source-filename>"
```

### 12. Post-Ingest Review

**a) Qualify** — ask:
- Did the source reveal connections between existing pages? → Note in wiki/log.md observation
- Did tag reuse work or did new tags proliferate? → Note if tags need cleanup in wiki/log.md
- Was the source too large for a single ingest? → Note chunking suggestion in wiki/log.md
- Did any extracted topic overlap ambiguously with an existing page? → Note merge candidate in wiki/log.md

**b) Report** — end with:
- `HEARTBEAT_OK` (skipped or no unprocessed sources)
- Full report (ingested — pages created/updated + source name)

## Reference

| Resource | Path | Scope |
|----------|------|-------|
| Wiki index | `wiki/index.md` | workspace |
| Wiki log | `wiki/log.md` | workspace |
| Source documents | `wiki/sources/` | workspace |
| Wiki pages | `wiki/pages/` | workspace |
| Identity | `IDENTITY.md` | workspace |
