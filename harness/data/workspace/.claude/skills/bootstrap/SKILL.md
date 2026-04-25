---
name: bootstrap
description: |
  Self-healing infrastructure check for the Ralph system. Verifies .ralph/ directory
  integrity, scans project health, and auto-repairs broken state.
  TRIGGER when: before /implement runs, after container restart, or when Ralph
  scripts are missing. Also triggers on: bootstrap ralph, fix ralph scripts,
  recover infrastructure, rebuild .ralph.
---

# Bootstrap (Infrastructure Self-Healing)

Verify Ralph infrastructure integrity and project health before any execution. Auto-repairs broken state instead of failing.

## Decision Flow

```mermaid
flowchart TD
    A["Step 1: Check .ralph/ integrity"] --> B{All 7 core files?}
    B -->|Yes| C["Step 2: Scan projects/*/ health"]
    B -->|Missing| D["Step 1b: Rebuild from templates"]
    D -->|Root .ralph/ exists| E["Copy from .ralph/"]
    D -->|Root .ralph/ missing| F["Rebuild from skill-embedded templates"]
    E --> C
    F --> C
    C --> G{Health check each project}
    G --> RUNNING[RUNNING: .git + IDENTITY.md + stack]
    G --> SCAFFOLD[SCAFFOLD: .git only — auto-repair on /implement]
    G --> INVALID[INVALID: no .git — skip]
    RUNNING --> H["Step 3: Write health-report.json"]
    SCAFFOLD --> H
    INVALID --> H
    H --> REPORT["Report: infra status + project list"]
```

## Instructions

### 1. Verify .ralph/ Directory Integrity

**Check 7 core files** exist in `.ralph/`:

```bash
CORE_FILES="ralph.sh ralph-phases.sh ralph-state.sh ralph-recovery.sh ralph-overseer.sh ralph-resume.sh CLAUDE.md AGENTS.md prompt.md"
MISSING=()

for f in $CORE_FILES; do
  if [ ! -f ".ralph/$f" ]; then
    MISSING+=("$f")
  fi
done
```

**If all present** → log `[bootstrap] .ralph/ integrity check: OK` → proceed to Step 2.

**If any missing** → Step 1b: Rebuild.

### 1b. Rebuild .ralph/ from Templates

**Priority 1: Copy from root .ralph/** (if the directory itself exists):
```bash
ROOT_RALPH_DIR=".ralph"

# Sync to each project's .ralph/ directory (per-project runtime)
for proj_dir in projects/*/; do
  [ -d "$proj_dir" ] || continue
  [ -d "$proj_dir/.git" ] || continue  # skip non-project dirs

  for f in $CORE_FILES; do
    if [ -f "$ROOT_RALPH_DIR/$f" ] && [ ! -f "$proj_dir.ralph/$f" ]; then
      mkdir -p "$proj_dir.ralph"
      cp "$ROOT_RALPH_DIR/$f" "$proj_dir.ralph/$f"
      echo "[bootstrap] Restored $proj_dir.ralph/$f from root"
    fi
  done

  # Make shell scripts executable
  chmod +x "$proj_dir.ralph/ralph.sh" "$proj_dir.ralph/ralph-phases.sh" \
    "$proj_dir.ralph/ralph-state.sh" "$proj_dir.ralph/ralph-recovery.sh" \
    "$proj_dir.ralph/ralph-overseer.sh" "$proj_dir.ralph/ralph-resume.sh" 2>/dev/null || true

  # Create symlink to shared phases directory
  if [ ! -L "$proj_dir.ralph/phases" ] && [ ! -d "$proj_dir.ralph/phases" ]; then
    mkdir -p "projects/.ralph/phases"
    ln -s "$(pwd)/projects/.ralph/phases" "$proj_dir.ralph/phases" 2>/dev/null || true
  fi
done
```

**Priority 2: Rebuild from skill-embedded templates** (if root .ralph/ is also missing or incomplete):

The `/implement` skill (Step 0.6) already has a copy mechanism, but it assumes `.ralph/` exists. This step handles the case where `.ralph/` itself needs reconstruction.

```bash
# Check if .ralph/ root directory is completely missing
if [ ! -d ".ralph" ]; then
  echo "[bootstrap] CRITICAL: .ralph/ root directory missing — rebuilding"
  mkdir -p .ralph

  # Source templates from the implement skill's Step 0.6 reference
  # These files MUST exist somewhere — check templates directory first
  TEMPLATE_DIR="templates/nestjs-vue/.ralph"

  if [ -d "$TEMPLATE_DIR" ]; then
    cp "$TEMPLATE_DIR"/* .ralph/
    echo "[bootstrap] Rebuilt .ralph/ from template"
  else
    # Last resort: create minimal ralph.sh stub
    cat > .ralph/ralph.sh << 'RALPH_EOF'
#!/usr/bin/env bash
# Minimal Ralph stub — full version should be restored from git
echo "FATAL: ralph.sh not properly installed. Restore from git."
exit 1
RALPH_EOF
    chmod +x .ralph/ralph.sh
    echo "[bootstrap] CRITICAL: Created stub ralph.sh — restore full version from git history"
  fi
fi

# Now ensure each project's .ralph/ is synced
for proj_dir in projects/*/; do
  [ -d "$proj_dir" ] || continue
  [ -d "$proj_dir/.git" ] || continue  # skip non-project dirs

  mkdir -p "$proj_dir.ralph"
  cp .ralph/ralph.sh "$proj_dir.ralph/" 2>/dev/null || true
  cp .ralph/ralph-phases.sh "$proj_dir.ralph/" 2>/dev/null || true
  cp .ralph/ralph-state.sh "$proj_dir.ralph/" 2>/dev/null || true
  cp .ralph/ralph-recovery.sh "$proj_dir.ralph/" 2>/dev/null || true
  cp .ralph/CLAUDE.md "$proj_dir.ralph/" 2>/dev/null || true
  cp .ralph/AGENTS.md "$proj_dir.ralph/" 2>/dev/null || true
  cp .ralph/prompt.md "$proj_dir.ralph/" 2>/dev/null || true
  cp .ralph/prd.json.example "$proj_dir.ralph/" 2>/dev/null || true

  chmod +x "$proj_dir.ralph/ralph.sh" 2>/dev/null || true
  chmod +x "$proj_dir.ralph/ralph-phases.sh" 2>/dev/null || true
  chmod +x "$proj_dir.ralph/ralph-state.sh" 2>/dev/null || true
  chmod +x "$proj_dir.ralph/ralph-recovery.sh" 2>/dev/null || true
  chmod +x "$proj_dir.ralph/ralph-overseer.sh" 2>/dev/null || true

  # Link to shared phases directory
  mkdir -p "projects/.ralph/phases"
  if [ ! -L "$proj_dir.ralph/phases" ] && [ ! -d "$proj_dir.ralph/phases" ]; then
    ln -s "$(pwd)/projects/.ralph/phases" "$proj_dir.ralph/phases" 2>/dev/null || true
  fi

  echo "[bootstrap] Synced .ralph/ → $proj_dir.ralph/"
done
```

### 2. Project Health Scan

A project is **runnable** as long as it is a git repository. Stack files are NOT
required — a scaffold project (`.git/` only) is valid; Ralph populates code on
the first iteration. Mark scaffold-only projects as `SCAFFOLD` so the operator can
see what state each project is in, but treat them as runnable for selection.

```bash
RUNNING_PROJECTS=()    # has .git/ + IDENTITY.md + stack files
SCAFFOLD_PROJECTS=()   # has .git/ only — Ralph will populate on first iteration
INVALID_PROJECTS=()    # no .git/ — likely a design/asset directory, skip

for dir in projects/*/; do
  [ -d "$dir" ] || continue
  NAME=$(basename "$dir")

  # Skip non-project directories (no git repo)
  if [ ! -d "$dir/.git" ]; then
    INVALID_PROJECTS+=("$NAME:no .git/ — not a project")
    echo "[bootstrap] $NAME: INVALID — no .git/ directory"
    continue
  fi

  HAS_IDENTITY=false
  HAS_STACK=false
  [ -f "$dir/IDENTITY.md" ] && HAS_IDENTITY=true
  if [ -f "$dir/backend/package.json" ] || [ -f "$dir/frontend/package.json" ] || \
     [ -f "$dir/package.json" ] || [ -d "$dir/src" ]; then
    HAS_STACK=true
  fi

  if [ "$HAS_IDENTITY" = "true" ] && [ "$HAS_STACK" = "true" ]; then
    RUNNING_PROJECTS+=("$NAME")
    echo "[bootstrap] $NAME: RUNNING (.git + IDENTITY.md + stack)"
  else
    REASONS=()
    [ "$HAS_IDENTITY" = "false" ] && REASONS+=("no IDENTITY.md")
    [ "$HAS_STACK" = "false" ] && REASONS+=("no stack files yet")
    SCAFFOLD_PROJECTS+=("$NAME:${REASONS[*]}")
    echo "[bootstrap] $NAME: SCAFFOLD — ${REASONS[*]} (auto-repair on first /implement run)"
  fi
done

# All RUNNING + SCAFFOLD projects are "healthy" for selection purposes
HEALTHY_PROJECTS=("${RUNNING_PROJECTS[@]}")
for entry in "${SCAFFOLD_PROJECTS[@]}"; do
  HEALTHY_PROJECTS+=("${entry%%:*}")
done
```

### 3. Write Health Report

Save scan results for downstream skills to read:

```bash
mkdir -p ~/.claude/memory/ralph-state

# Build JSON report
cat > ~/.claude/memory/ralph-state/health-report.json << EOF
{
  "timestamp": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "infrastructure": "OK",
  "ralphCoreFiles": "$(echo $CORE_FILES | wc -w | tr -d ' ') total, $(echo ${#MISSING[@]} | tr -d ' ') missing",
  "runningProjects": $(printf '%s\n' "${RUNNING_PROJECTS[@]}" | jq -R . | jq -s .),
  "scaffoldProjects": $(printf '%s\n' "${SCAFFOLD_PROJECTS[@]}" | jq -R . | jq -s .),
  "invalidProjects": $(printf '%s\n' "${INVALID_PROJECTS[@]}" | jq -R . | jq -s .),
  "healthyProjects": $(printf '%s\n' "${HEALTHY_PROJECTS[@]}" | jq -R . | jq -s .),
  "notes": "$( [ ${#MISSING[@]} -gt 0 ] && echo "Rebuilt missing: ${MISSING[*]}" || echo "All files present" )"
}
EOF

echo "[bootstrap] Health report saved to ~/.claude/memory/ralph-state/health-report.json"
```

### 4. Report

Output summary:

```
[bootstrap] Infrastructure: OK|REPAIRED
[bootstrap] Projects: N running, M scaffold, K invalid
[bootstrap] Running:  project-a, project-b
[bootstrap] Scaffold: project-c (will auto-repair on /implement)
[bootstrap] Invalid:  project-d (no .git/)
```

**If 0 runnable projects (running + scaffold)**: report `FATAL: no runnable projects found` → Memory Protocol → exit. This means either no projects exist or every directory under `projects/` lacks `.git/`.

## Reference

| Resource | Path |
|----------|------|
| Root Ralph scripts (templates) | `.ralph/` |
| Project Ralph scripts (runtime) | `projects/$PROJECT_NAME/.ralph/` |
| Shared phases directory | `projects/.ralph/phases/` (symlinked) |
| Health report | `~/.claude/memory/ralph-state/health-report.json` |
| Project template | `templates/nestjs-vue/` |
