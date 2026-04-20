---
name: ci-status
description: |
  Run local CI checks and report pass/fail with failure details.
  A feature is not done until local CI passes.
  TRIGGER when: after creating feature branch, after committing changes,
  when asked to check CI, or when verifying that work is complete.
---

# CI Status (Local Git Workflow)

Run the local CI checker script and report results. A feature is not complete until all CI checks pass.

## Instructions

### 1. Run CI Checks

```bash
.claude/skills/ci-status/ci-local.sh [projects/$PROJECT_NAME]
```

The script runs checks per subproject (backend + frontend) and stops at the first failure in each:

Backend (4 steps):
1. Lint (`npm run lint`)
2. Build + type-check (`npm run build` — `nest build` includes TypeScript compilation)
3. Prisma generate (`npx prisma generate`)
4. Test (`npm run test` — Jest)

Frontend (4 steps):
5. Lint (`npm run lint`)
6. Format check (`npx prettier --check`)
7. Build + type-check (`npm run build` — `vue-tsc --noEmit && vite build`)
8. Test (`npm run test` — Vitest, if script exists)

### 2. Check the Result

**If CI passes:**
- Script exits with code 0
- Output shows `✅ CI: ALL CHECKS PASSED`
- Log: `[ci-status] PASS: All local CI checks passed`

**If CI fails:**
- Script exits with code 1
- Output shows which step failed
- Check the corresponding log file:
  - `/tmp/ci-lint-backend.log` - Backend ESLint errors
  - `/tmp/ci-build-backend.log` - Backend build/type errors
  - `/tmp/ci-prisma.log` - Prisma generation errors
  - `/tmp/ci-test-backend.log` - Backend test failures
  - `/tmp/ci-lint-frontend.log` - Frontend ESLint errors
  - `/tmp/ci-format.log` - Frontend Prettier issues
  - `/tmp/ci-build-frontend.log` - Frontend build/type errors
  - `/tmp/ci-test-frontend.log` - Frontend test failures

### 3. Handle Failures

For each failure:

**Backend lint errors:**
```bash
cd projects/$PROJECT_NAME/backend
npm run lint 2>&1 | head -30  # See first errors
# Fix the reported issues
```

**Backend build/type errors:**
```bash
cd projects/$PROJECT_NAME/backend
npm run build 2>&1 | head -50  # See build errors
# Fix compilation errors
```

**Prisma generation errors:**
```bash
cd projects/$PROJECT_NAME/backend
npx prisma generate 2>&1 | head -30  # See first errors
# Fix schema.prisma issues
```

**Backend test failures:**
```bash
cd projects/$PROJECT_NAME/backend
npm run test 2>&1 | head -50  # See failing tests
# Fix test failures or update test expectations
```

**Frontend lint errors:**
```bash
cd projects/$PROJECT_NAME/frontend
npm run lint 2>&1 | head -30  # See first errors
# Fix the reported issues
```

**Frontend format errors:**
```bash
cd projects/$PROJECT_NAME/frontend
npx prettier --write "src/**/*.{vue,ts,js}"  # Auto-fix formatting
```

**Frontend build/type errors:**
```bash
cd projects/$PROJECT_NAME/frontend
npm run build 2>&1 | head -50  # See build errors
# Fix TypeScript errors (vue-tsc is part of build)
```

**Frontend test failures:**
```bash
cd projects/$PROJECT_NAME/frontend
npm run test 2>&1 | head -50  # See failing tests
# Fix test failures or update test expectations
```

### 4. Re-run CI After Fix

After fixing issues, re-run the checks from step 1. Repeat until all pass.

## Quick Fix Commands

Before running full CI, you can fix common issues:

```bash
cd projects/$PROJECT_NAME

# Backend: auto-fix lint
cd backend && npm run lint --fix

# Frontend: auto-fix format
cd frontend && npx prettier --write "src/**/*.{vue,ts,js}"
```

## CI Pipeline Steps

The local CI checker runs these steps in order across both subprojects:

| Step | Command | Target | Checks |
|------|---------|--------|--------|
| 1 | `npm run lint` | Backend | ESLint rules, no errors/warnings |
| 2 | `npm run build` | Backend | TypeScript compiles (`nest build`) |
| 3 | `npx prisma generate` | Backend | Prisma client generates from schema |
| 4 | `npm run test` | Backend | Jest tests pass |
| 5 | `npm run lint` | Frontend | ESLint rules, no errors/warnings |
| 6 | `npx prettier --check` | Frontend | Prettier format matches |
| 7 | `npm run build` | Frontend | `vue-tsc --noEmit && vite build` |
| 8 | `npm run test` | Frontend | Vitest tests pass (if script exists) |

## CI Log Files

| Log File | Contains |
|----------|----------|
| `/tmp/ci-lint-backend.log` | Backend ESLint output |
| `/tmp/ci-build-backend.log` | Backend build/type errors |
| `/tmp/ci-prisma.log` | Prisma generate output |
| `/tmp/ci-test-backend.log` | Backend test failures |
| `/tmp/ci-lint-frontend.log` | Frontend ESLint output |
| `/tmp/ci-format.log` | Frontend Prettier check output |
| `/tmp/ci-build-frontend.log` | Frontend build/type errors |
| `/tmp/ci-test-frontend.log` | Frontend test failures |

## Reporting

**On success:**
```
[ci-status] PASS: All 8 CI checks passed
- Backend lint: PASS
- Backend build: PASS
- Prisma: PASS
- Backend test: PASS
- Frontend lint: PASS
- Frontend format: PASS
- Frontend build: PASS
- Frontend test: PASS
```

**On failure:**
```
[ci-status] FAIL: CI check failed at step: <N/8> (<subproject> <step>)
Error: <error message from log>
Suggested fix: <how to fix>
```
