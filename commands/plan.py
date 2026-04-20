"""harness plan — create a PRD template for a feature.

Guides the user through PRD creation by scaffolding a template file
in projects/<project>/tasks/prd-<feature>.md.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.commands.common import resolve_project


def register_plan(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("plan", help="Create a PRD template for a feature")
    parser.add_argument("feature", help="Feature name (kebab-case recommended)")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("--title", help="Feature title (default: derived from feature name)")
    parser.set_defaults(func=handle_plan)


def _to_kebab(name: str) -> str:
    return re.sub(r"[\s_]+", "-", name).lower()


def _prd_template(title: str, feature: str) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    return f"""# PRD: {title}

## Introduction

Brief description of the feature and the problem it solves.

## Goals

- Specific, measurable objective
- Another objective

## User Stories

### US-001: Core functionality

**Description:** As a [user], I want [feature] so that [benefit].

**Acceptance Criteria:**

- [ ] Specific verifiable criterion
- [ ] Typecheck/lint passes
- [ ] **[UI stories only]** Verify in browser

### US-002: Related functionality

**Description:** As a [user], I want [feature] so that [benefit].

**Acceptance Criteria:**

- [ ] Specific verifiable criterion
- [ ] Typecheck/lint passes

## Functional Requirements

- FR-1: The system must allow users to...
- FR-2: When a user clicks X, the system must...

## Non-Goals

- What this feature will NOT include

## Design Considerations

- UI/UX requirements
- Link to mockups if available

## Technical Considerations

- Known constraints or dependencies
- Integration points with existing systems

## Success Metrics

- How will success be measured?

## Open Questions

- Remaining questions or areas needing clarification

---
Generated: {today}
Feature: {feature}
"""


def handle_plan(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    feature = _to_kebab(args.feature)
    title = args.title or feature.replace("-", " ").title()

    tasks_dir = project / "tasks"
    tasks_dir.mkdir(exist_ok=True)

    prd_path = tasks_dir / f"prd-{feature}.md"
    if prd_path.exists():
        print(warn(f"PRD already exists at {prd_path}"))
        print(info("Edit the existing file or use a different feature name."))
        return 0

    prd_path.write_text(_prd_template(title, feature), encoding="utf-8")

    print(ok(f"PRD template created: {prd_path}"))
    print()
    print("Next steps:")
    print(f"  1. Edit {prd_path}")
    print(f"  2. Fill in user stories, acceptance criteria, and functional requirements")
    print(f"  3. Run: harness implement {project.name}")
    print()
    print(info("Tip: For complex features, consider using Claude Code's /prd skill"))
    print(info("      to generate a more detailed PRD interactively."))

    return 0
