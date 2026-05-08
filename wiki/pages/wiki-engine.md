---
title: "Wiki Engine"
description: "Python wiki engine with page management, index tracking, lint checks, and git diff sync for the harness knowledge base"
type: entity
tags: [wiki, page, index, lint, sync, knowledge-base, frontmatter]
sources: [harness/wiki/page.py, harness/wiki/index.py, harness/wiki/lint.py, harness/wiki/sync.py, harness/wiki/log.py]
created: 2026-04-29
updated: 2026-05-08
related: [wiki-skills-boundary.md]
---

# Wiki Engine

Python module (`harness/wiki/`) providing structural operations for the harness knowledge base.

## Module Structure

| Module | Purpose |
|--------|---------|
| `page.py` | PageFrontmatter dataclass, parse/write/update/create page operations |
| `index.py` | IndexEntry dataclass, parse/write/add/update/rebuild index operations |
| `log.py` | append_log, rotate_log (>200 entries), last_operation_date |
| `lint.py` | 9 structural checks with auto-fix support |
| `sync.py` | Git diff detection, ARCH/BEHAVIOR/MINOR classification, keyword matching |

## Page Format

Every wiki page has YAML frontmatter + markdown body:

```yaml
---
title: "Page Title"
description: "One-line summary"
type: entity | concept | synthesis
tags: [tag1, tag2]
sources: [source-file.md]
created: YYYY-MM-DD
updated: YYYY-MM-DD
related: [other-page.md]
---
```

## 9 Lint Checks

0. Index integrity — index.md exists with valid table
1. Orphan pages — pages not in index
2. Phantom entries — index rows pointing to missing files
3. Stale pages — page updated before source modification
4. Broken crossrefs — related links to missing pages
5. Missing sources — source file references to non-existent files
6. Tag consistency — near-duplicate tags (case, plural, hyphen variants)
7. Unsourced pages — non-synthesis pages without sources
8. Log staleness — log.md >7 days without entries when wiki has pages

## CLI

```bash
harness wiki init              # Create wiki/ structure
harness wiki lint [--fix]      # Run checks, auto-fix
harness wiki sync push --json  # Detect code changes
harness wiki sync pull --keywords "..."  # Find relevant pages
harness wiki status --json     # Health overview
```

## See Also

- [Wiki Skills & Memory Boundary](wiki-skills-boundary.md)

