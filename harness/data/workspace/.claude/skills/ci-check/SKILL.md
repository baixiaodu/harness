---
name: ci-check
description: |
  Run local CI checks and report pass/fail with failure details.
  A feature is not done until local CI passes.
  TRIGGER when: after creating feature branch, after committing changes,
  when asked to check CI, or when verifying that work is complete.
---

# CI Check (Local Git Workflow)

Run the local CI checker script and report results. A feature is not complete until all CI checks pass.

## Instructions

### 1. Run Local CI Checker

```bash
.claude/skills/ci-status/ci-local.sh
```

This script runs all CI checks in order:
1. Lint (`npm run lint`)
2. Format check (`npm run format:check`)
3. Type check (`npm run type-check`)
4. Prisma generate (`npx prisma generate`)
5. Build (`npm run build`)
6. Test (`npm test`)

### 2. Check the Result

**If CI passes:**
- Script exits with code 0
- Output shows `✅ CI: ALL CHECKS PASSED`
- Log: `[ci-check] PASS: All local CI checks passed`

**If CI fails:**
- Script exits with code 1
- Output shows which step failed
- Check the corresponding log file:
  - `/tmp/ci-lint.log` - ESLint errors
  - `/tmp/ci-format.log` - Prettier issues
  - `/tmp/ci-typecheck.log` - TypeScript errors
  - `/tmp/ci-prisma.log` - Prisma generation errors
  - `/tmp/ci-build.log` - Build errors
  - `/tmp/ci-test.log` - Test failures

### 3. Handle Failures

For each failure:

**Lint errors:**
```bash
cd projects/$PROJECT_NAME  # or projects/nestjs-vue if default
npm run lint 2>&1 | head -30  # See first errors
# Fix the reported issues
```

**Format errors:**
```bash
cd projects/$PROJECT_NAME
npm run format  # Auto-fix formatting
```

**Type errors:**
```bash
cd projects/$PROJECT_NAME
npm run type-check 2>&1 | head -30  # See first errors
# Fix type mismatches
```

**Build errors:**
```bash
cd projects/$PROJECT_NAME
npm run build 2>&1 | head -50  # See build errors
# Fix compilation errors
```

**Test failures:**
```bash
cd projects/$PROJECT_NAME
npm test 2>&1 | head -50  # See failing tests
# Fix test failures or update test expectations
```

### 4. Re-run CI After Fix

After fixing issues:

```bash
.claude/skills/ci-status/ci-local.sh
```

Repeat until CI passes.

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PROJECT_NAME` | `nestjs-vue` | Project directory name |
| `CI_LOG_DIR` | `/tmp/` | Directory for CI log files |

## CI Pipeline Steps

The local CI checker runs these steps in order:

| Step | Command | Checks |
|------|---------|--------|
| 1 | `npm run lint` | ESLint rules, no errors/warnings |
| 2 | `npm run format:check` | Prettier format matches |
| 3 | `npm run type-check` | TypeScript compiles, no errors |
| 4 | `npx prisma generate` | Prisma client generates |
| 5 | `npm run build` | Full build succeeds |
| 6 | `npm test` | All tests pass |

## Pre-flight Quick Check

Before running full CI, you can run individual checks:

```bash
cd projects/$PROJECT_NAME  # default: nestjs-vue

# Quick type check
npm run type-check

# Quick lint fix
npm run lint --fix

# Quick format fix
npm run format
```

## CI Log Files

| Log File | Contains |
|----------|----------|
| `/tmp/ci-lint.log` | ESLint output |
| `/tmp/ci-format.log` | Prettier check output |
| `/tmp/ci-typecheck.log` | TypeScript errors |
| `/tmp/ci-prisma.log` | Prisma generate output |
| `/tmp/ci-build.log` | Build errors |
| `/tmp/ci-test.log` | Test failures |

## Reporting

**On success:**
```
[ci-check] PASS: All 6 CI checks passed
- Lint: PASS
- Format: PASS
- Typecheck: PASS
- Prisma: PASS
- Build: PASS
- Test: PASS
```

**On failure:**
```
[ci-check] FAIL: CI check failed at step: <step>
Error: <error message from log>
Suggested fix: <how to fix>
```

## Memory Protocol

After running CI:

1. **Log** - Append to `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`:
   ```markdown
   ## CI Check — HH:MM UTC
   - **Result**: PASS | FAIL
   - **Project**: $PROJECT_NAME
   - **Action**: Ran local CI checks
   - **Observation**: [one sentence]
   ```

2. **Qualify** - Did I learn something durable about CI requirements?

3. **Improve** - If yes, update `projects/$PROJECT_NAME/MEMORY.md`
