# Code Quality

- TypeScript strict mode — no `any`, no `@ts-ignore`, no `@ts-expect-error` without justification
- All exports must be typed explicitly — no inferred return types on public functions
- Run `npm run lint && npm run format:check && npm run type-check` before considering code complete
- Use `npm run format` (Prettier) to fix formatting, not manual edits
- Prefer small, focused functions over large ones
- Name files in kebab-case, components in PascalCase, utilities in camelCase

## Testing Requirements (MANDATORY)

### New Code Must Include Tests

| Code Type | Test Requirement | Enforcement |
|-----------|------------------|-------------|
| **Backend Service** | `*.spec.ts` covering all public methods | Pre-commit check |
| **Backend API/Controller** | E2E test for each endpoint | CI check |
| **Frontend Component** | Unit test for props, emits, user interactions | CI check |
| **Frontend Composable** | Unit test covering all returned values | Pre-commit check |
| **Utility Functions** | Unit test with edge cases | Pre-commit check |

### Coverage Thresholds

```json
{
  "backend": {
    "statements": 80,
    "branches": 75,
    "functions": 85,
    "lines": 80
  },
  "frontend": {
    "statements": 75,
    "branches": 70,
    "functions": 80,
    "lines": 75
  }
}
```

### Test File Naming

- **Backend**: `*.spec.ts` alongside source code (e.g., `user.service.ts` → `user.service.spec.ts`)
- **Frontend**: `*.test.ts` or `*.test.tsx` in `__tests__/` directory or alongside component

### Pre-Commit Enforcement

Pre-commit hook runs:
1. `npm run test -- --passWithNoTests` (allow new projects to bootstrap)
2. If test files exist, they must pass
3. New Service/Composable without test file → commit rejected

### CI Enforcement

CI runs on every push:
1. `npm run test` — must pass
2. `npm run test:coverage` — coverage must meet thresholds
3. Coverage report generated at `coverage/lcov-report/index.html`

### Exceptions

Exceptions require explicit approval in MR:
- Pure configuration changes
- Documentation-only changes
- Emergency hotfixes (must add tests within 48 hours)
