# Ralph Harness System — Expert Evaluation Report

> Date: 2026-04-15 | Scope: All 7 Ralph scripts (3,403 lines) + supporting infrastructure

---

## 1. Executive Summary

The Ralph autonomous agent system is a **mature, well-architected bash orchestration layer** that wraps an LLM (Claude Code) in a protective loop for autonomous coding. It demonstrates strong engineering instincts: defensive state management, multi-layer failure recovery, and clear separation of concerns between template and runtime. However, it carries significant complexity debt in bash, lacks automated testing, and has several tight-coupling risks that will surface under multi-project load.

**Overall maturity: B+ (Production-capable with known fragility edges)**

---

## 2. Architecture Strengths

### 2.1 Template/Runtime Separation
Walking up to find `ralph-state.sh` (templates) vs. using the nearest `.ralph/` with `prd.json` (runtime) is the right call. It solves the "where do scripts live vs. where does state live" problem cleanly. The directory-walking loop (depth 0-4) is pragmatic.

**Verdict: A** — Clean, portable, handles both single-project and multi-project layouts.

### 2.2 Multi-Layer Anti-Spin Protection (7 Layers)

| Layer | What It Catches | Confidence |
|-------|-----------------|------------|
| Idle detection (<60s, 3×) | Agent making trivial edits | Medium |
| Git diff verification (5× no-change) | Agent producing zero code changes | High |
| Story iteration budget (40% ceiling) | Single story consuming all iterations | High |
| Exponential backoff (guardian) | Crash-loop prevention | High |
| False-complete guard (all-skip) | Agent completing nothing but reporting done | High |
| Lifetime limit (overseer, 2h) | Daemon never dying | High |
| Post-recovery verification (>4 failures → auto-skip) | Recovery making things worse | Medium |

**Verdict: A-** — Comprehensive coverage. The idle threshold (60s) is somewhat arbitrary — fast but correct iterations could trigger false positives.

### 2.3 EXIT Trap for State Persistence
The `trap cleanup_on_exit EXIT` at line 238 of `ralph.sh` is a critical safety net. It catches OOM kills, timeouts, SIGTERM, and normal exits — mapping exit codes to semantic status labels. This is the kind of thing that's invisible when it works and catastrophic when it doesn't.

**Verdict: A** — Essential, well-implemented.

### 2.4 Dual-Mode Observation (Guardian + Overseer)
- **Guardian** (external, cron-triggered, lightweight): Detects dead sessions, checks backoff, triggers resume. Pure shell, no dependencies.
- **Overseer** (internal, in-session daemon): Real-time pattern detection — spinning, stuck stories, memory pressure, phase transitions.

The two complement each other well: Guardian handles "Ralph is dead," Overseer handles "Ralph is alive but stuck."

**Verdict: A-** — Good architectural split. Guardian at 3-min cron intervals is reasonable.

### 2.5 Git Stash Working Tree Snapshots
The `_ensure_ralph_gitignore()` + `git stash push -u -- ':!.ralph/'` pattern preserves uncommitted changes across crash/recovery cycles. The self-healing check after each snapshot (re-read state files, restore from stash if missing) is defensive engineering done right.

**Verdict: A** — Solves a real problem that would otherwise silently destroy work.

### 2.6 Recovery Engine
`ralph-recovery.sh` classifies failures (timeout, oom_kill, missing_dependency, disk_full, idle_loop, crash) and applies targeted fixes. The max-attempt guard with auto-skip prevents infinite recovery loops.

**Verdict: B+** — Good failure taxonomy, but the fix strategies are somewhat surface-level (e.g., "retry_as_is" for unknown crashes).

---

## 3. Risk Areas & Technical Debt

### 3.1 Bash Complexity Ceiling (CRITICAL)
**3,403 lines of bash** across 7 scripts is approaching a maintainability cliff. Bash has no type system, no IDE support, poor error messages, and escaping hell for JSON manipulation. The heavy reliance on `jq` inline (see `ralph.sh:126-157`, `ralph-state.sh:126-157`) means any JSON structure change silently breaks things.

**Specific risks:**
- `jq` filter strings are untested — a missing field causes `|| echo "0"` fallbacks that mask real errors
- The `$TMP` file pattern (`"${file}.tmp"`) is used ~30 times — any interrupted write leaves corrupt state
- `set -eo pipefail` in `ralph.sh` means any failed `jq` call kills the entire loop, potentially losing work

**Recommendation:** Consider a thin Python/Node wrapper for state management. Keep bash for process orchestration (tmux, timeout), move JSON/state to a real language.

### 3.2 Directory Resolution Duplication
The same 12-line directory-walking loop appears in **6 of 7 scripts** (ralph.sh, ralph-guardian.sh, ralph-overseer.sh, ralph-recovery.sh, ralph-watchdog.sh, ralph-phases.sh). This is copy-paste duplication — if the walking logic changes, all 6 copies need updating.

**Recommendation:** Move this to `ralph-state.sh` as a function (`resolve_templates_dir()`) and source it everywhere.

### 3.3 No Automated Testing
There are zero tests for any Ralph script. This is the single biggest risk factor. The state management functions (`state_init`, `state_update_iteration`, `state_record_failure`) are pure enough to unit-test with `bats` (Bash Automated Testing System), but nothing exists.

**Impact:** Every change to state format, jq filter, or file layout is a potential regression.

**Recommendation:** Add `bats` tests for the 8 core functions in `ralph-state.sh`. Test with valid JSON, missing fields, and edge cases.

### 3.4 Tight Coupling to Claude Code CLI
`ralph.sh:507` hard-codes `claude --dangerously-skip-permissions --no-session-persistence`. The `--tool` flag supports `amp` and `claude` but the prompt construction (line 487-502) assumes specific file layouts (`CLAUDE.md`, `prompt.md`).

**Risk:** If Claude Code's CLI interface changes (flags, behavior), Ralph breaks with no graceful fallback.

### 3.5 Memory Management on macOS
The memory detection logic (`ralph.sh:164-191`) sums `Pages free + purgeable + speculative + inactive` — this is aggressive. macOS memory management is nuanced, and "available" memory ≠ "safe to use." The OOM kill recovery clears build caches but doesn't address the root cause (Claude Code's memory consumption).

### 3.6 State File Atomicity
The `jq ... > "${file}.tmp" && mv "$tmp" "$file"` pattern is good for atomicity in theory, but:
- If the `jq` command fails (bad filter, missing field), the `.tmp` file contains garbage or is empty
- The `mv` still executes because `set -e` only catches the pipeline, and `|| echo "0"` masks errors
- On crash during `mv`, you get a corrupt `.tmp` file

**Recommendation:** Use `mktemp` for temp files, verify JSON validity before `mv`.

### 3.7 Guardian Backoff Date Parsing (macOS vs Linux)
`ralph-guardian.sh:94` uses `date -j -f "%Y-%m-%dT%H:%M:%S+08:00"` — this is macOS-specific. On Linux (GNU date), this will fail silently and return epoch 0, which means the backoff check will always pass.

### 3.8 Prompt.md Duplication
There are **two versions** of prompt.md:
- `.ralph/prompt.md` (186 lines) — the current agent instructions
- An older version embedded in `AGENTS.md` (331 lines) — includes US-FINAL breakdown, design reference protocol, browser QA details

The `.ralph/CLAUDE.md` (agent execution rules) and `.ralph/prompt.md` (agent task definition) split is good, but the content overlap between `prompt.md` and `AGENTS.md` creates a maintenance burden — changes to one need to be reflected in the other.

---

## 4. Scalability Concerns

### 4.1 Multi-Project Guardian Scan
The guardian scans `projects/*/.ralph/session-state.json` sequentially. With 10+ projects, each requiring `tmux has-session`, `jq` reads, and `stat` calls, a single scan could take 5-10 seconds. At 3-minute intervals, this is fine. At higher project counts (>20), it becomes a concern.

### 4.2 No Project Isolation
If Project A's Ralph session crashes and the guardian triggers a resume, there's no consideration for system-wide resource impact. Multiple simultaneous Ralph sessions could overwhelm memory (each Claude Code session consumes ~500MB-1GB).

### 4.3 tmux Session Naming Collisions
All sessions are named `ralph-{project_name}`. If two workspaces on the same machine both have a project named "my-app", they'll collide. This is unlikely in production but worth noting.

---

## 5. Recommendations (Prioritized)

### P0 — Do Now
1. **Add bats tests for ralph-state.sh** — The 8 core state functions are the system's backbone. Test them.
2. **Deduplicate directory resolution** — Move the walking loop to `ralph-state.sh` as a shared function.
3. **Fix guardian date parsing** — Use a portable approach or detect OS.

### P1 — Do Soon
4. **Consider Python/Node for state layer** — Move `ralph-state.sh` functions to a real language with JSON types, tests, and error handling.
5. **Add JSON schema validation** — Validate `session-state.json`, `prd.json`, `failure-snapshot.json` on read/write to catch format drift early.
6. **Consolidate prompt.md vs AGENTS.md** — Single source of truth for agent instructions.

### P2 — Plan For
7. **Resource budgeting per project** — Guardian should check system memory before resuming a session.
8. **Structured logging** — Replace `echo` with JSON-structured logs for easier post-mortem analysis.
9. **Performance profiling** — Measure how long each Ralph iteration takes (setup, LLM call, post-processing) to identify bottlenecks.

---

## 6. Summary Ratings

| Dimension | Rating | Notes |
|-----------|--------|-------|
| Architecture | A | Clean separation, multi-layer defense, good recovery design |
| Reliability | B+ | EXIT trap, backoff, and self-healing are strong. No tests weaken confidence. |
| Maintainability | C+ | 3,400 lines of bash, duplicated logic, no tests |
| Observability | B+ | State files, progress logs, overseer alerts. Needs structured logging. |
| Scalability | B- | Sequential guardian scan, no resource budgeting |
| Security | B | Git safety rules are good. No credential handling concerns. |
| **Overall** | **B+** | Production-capable with known fragility edges. Testing and refactoring would push it to A. |

---

*Report generated by expert review of all 7 Ralph scripts, state management library, agent instructions, and supporting infrastructure.*
