# Testing

**All new code MUST include tests.**

## File Naming

| Type | Convention | Location |
|------|-----------|----------|
| Backend unit | `*.spec.ts` | Alongside source |
| Backend E2E | `*.e2e-spec.ts` | `test/` directory |
| Frontend unit | `*.test.ts` | Alongside source or `__tests__/` |
| Frontend component | `*.test.tsx` | Alongside component |

## Coverage Thresholds

| Module | Statements | Branches | Functions | Lines |
|--------|------------|----------|-----------|-------|
| Backend | ≥80% | ≥75% | ≥85% | ≥80% |
| Frontend | ≥75% | ≥70% | ≥80% | ≥75% |

## Rules

- Backend: test business logic in services (Jest + Supertest), mock external deps only
- Frontend: test user behavior not implementation (Vitest + Vue Test Utils)
- Pre-commit: `npm test -- --passWithNoTests`; new Service/Composable without test → rejected
- CI: `npm test` + `npm run test:coverage`; coverage must meet thresholds
- Exceptions (config-only, docs-only, emergency hotfix) require explicit MR approval

## Test Code Types

| Code Type | Required Test |
|-----------|--------------|
| Backend Service | `*.spec.ts` covering all public methods |
| Backend API/Controller | E2E test per endpoint |
| Frontend Component | Props, emits, interactions |
| Frontend Composable | All returned values |
| Utility Functions | Edge cases |
