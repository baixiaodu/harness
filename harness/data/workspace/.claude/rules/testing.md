---
paths:
  - "projects/*/backend/src/**/*.test.ts"
  - "projects/*/backend/src/**/*.spec.ts"
  - "projects/*/backend/test/**/*"
  - "projects/*/backend/jest.config.ts"
  - "projects/*/frontend/src/**/*.test.ts"
  - "projects/*/frontend/src/**/*.spec.ts"
  - "projects/*/frontend/vitest.config.ts"
---

# Testing

**MANDATORY**: All new code MUST include tests. See `.claude/rules/code-quality.md` for enforcement rules.

## Backend (NestJS + Jest)

- Unit tests: `*.spec.ts` files alongside source code
- E2E tests: `test/**/*.e2e-spec.ts` using Supertest
- Test business logic in services, not controllers
- Mock external dependencies, not internal modules

```typescript
// Example service test
describe('UserService', () => {
  let service: UserService;
  let prisma: PrismaService;

  beforeEach(async () => {
    const module = await Test.createTestingModule({
      providers: [
        UserService,
        { provide: PrismaService, useValue: mockPrisma },
      ],
    }).compile();
    service = module.get(UserService);
  });

  it('should create a user', async () => {
    mockPrisma.user.create.mockResolvedValue({ id: 1, email: 'test@example.com' });
    const user = await service.create({ email: 'test@example.com' });
    expect(user.email).toBe('test@example.com');
  });
});
```

## Frontend (Vue3 + Vitest)

- Unit tests: `*.test.ts` for composables and utilities
- Component tests: `*.test.tsx` with Vue Test Utils
- Test user behavior, not implementation details
- Use `screen.getByRole` over `getByTestId`

```typescript
// Example composable test
import { renderHook } from '@vue/test-utils'
import { useCounter } from './useCounter'

describe('useCounter', () => {
  it('should increment counter', () => {
    const { result } = renderHook(() => useCounter())
    result.value.increment()
    expect(result.value.count).toBe(1)
  })
})
```

## General

- Each test file should be self-contained
- Use descriptive test names: `should return 404 when user not found`
- Run `npm test` for unit tests, `npm run test:e2e` for E2E

## data-testid Convention

### Purpose

`data-testid` provides stable, implementation-independent selectors for component testing. Unlike CSS classes or DOM structure, testids won't break when refactoring.

### Naming Rules

```
<component>-<element>-<state/action>
```

| Part | Description | Example |
|------|-------------|---------|
| component | Parent component name (kebab-case) | `login`, `user-profile` |
| element | Element type or purpose | `submit-button`, `email-input` |
| state/action | Optional: state or action | `error`, `loading`, `active` |

### Examples

```vue
<!-- LoginForm.vue -->
<template>
  <form>
    <input
      type="email"
      data-testid="login-email-input"
      v-model="email"
    />
    <input
      type="password"
      data-testid="login-password-input"
      v-model="password"
    />
    <button
      type="submit"
      data-testid="login-submit-button"
      :disabled="isLoading"
    >
      {{ isLoading ? 'Loading...' : 'Login' }}
    </button>
    <div
      v-if="error"
      data-testid="login-error-message"
    >
      {{ error }}
    </div>
  </form>
</template>
```

### Test Usage

```typescript
// ✅ Good: Using data-testid
import { screen, fireEvent } from '@testing-library/vue'

it('should submit form with valid data', async () => {
  const emailInput = screen.getByTestId('login-email-input')
  const passwordInput = screen.getByTestId('login-password-input')
  const submitButton = screen.getByTestId('login-submit-button')

  await fireEvent.update(emailInput, 'test@example.com')
  await fireEvent.update(passwordInput, 'password123')
  await fireEvent.click(submitButton)

  expect(screen.getByTestId('login-error-message')).not.toBeInTheDocument()
})

// ❌ Bad: Using implementation-dependent selectors
// Don't do this:
screen.getByRole('button', { name: 'Login' })  // Text may change
screen.getByClass('.btn-primary')              // CSS class may change
screen.getByTag('input[type="email"]')         // Input type may change
```

### When to Use

| Use data-testid | Use role/query |
|-----------------|----------------|
| Complex components | Simple native elements |
| Dynamic content | Static content |
| Multiple similar elements | Unique elements |
| Refactoring-prone areas | Stable UI patterns |

### Eslint Rule (Recommended)

```javascript
// .eslintrc.js
module.exports = {
  rules: {
    // Enforce data-testid on interactive elements
    '@testing-library/prefer-screen-queries': 'warn',
  }
}
```

## Test Coverage Requirements

### Minimum Coverage Thresholds

| Module | Statements | Branches | Functions | Lines |
|--------|------------|----------|-----------|-------|
| Backend | ≥80% | ≥75% | ≥85% | ≥80% |
| Frontend | ≥75% | ≥70% | ≥80% | ≥75% |

### How to Check Coverage

```bash
# Backend
cd projects/nestjs-vue/backend
npm run test:cov

# Frontend
cd projects/nestjs-vue/frontend
npm run test:coverage
```

### Coverage Report Location

- Backend: `projects/nestjs-vue/backend/coverage/lcov-report/index.html`
- Frontend: `projects/nestjs-vue/frontend/coverage/index.html`

## Test File Structure

```
projects/nestjs-vue/
├── backend/
│   ├── src/
│   │   ├── modules/
│   │   │   ├── user/
│   │   │   │   ├── user.service.ts
│   │   │   │   └── user.service.spec.ts    # REQUIRED
│   │   │   └── auth/
│   │   │       ├── auth.controller.ts
│   │   │       ├── auth.service.ts
│   │   │       ├── auth.service.spec.ts    # REQUIRED
│   │   │       └── auth.controller.spec.ts # REQUIRED
│   │   └── prisma/
│   │       └── prisma.service.spec.ts      # REQUIRED
│   └── test/
│       ├── app.e2e-spec.ts                 # REQUIRED for API endpoints
│       └── jest-e2e.json
│
└── frontend/
    └── src/
        ├── components/
        │   ├── Button/
        │   │   ├── Button.vue
        │   │   └── Button.test.ts          # REQUIRED
        │   └── LoginForm/
        │       ├── LoginForm.vue
        │       └── LoginForm.test.ts       # REQUIRED
        ├── composables/
        │   ├── useAuth.ts
        │   └── useAuth.test.ts             # REQUIRED
        └── __tests__/
            └── utils.test.ts               # Utility tests
```
