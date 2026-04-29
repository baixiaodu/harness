# Phase Templates

Select phase template based on requirement type and complexity.

## Template: Feature

```
Phase 1: Foundation      → Data model, shared types, base config, necessary scaffolding
Phase 2: Core Backend    → API endpoints, business logic, auth/middleware (each with unit tests)
Phase 3: Core Frontend   → UI components, pages, state management (each with unit tests)
Phase 4: Integration     → Frontend-backend wiring, E2E tests, API contract verification
Phase 5: Polish          → Docs, cleanup, performance, edge cases
```

**Testing is embedded — NOT a separate phase.** Every backend and frontend story includes its own unit tests. Integration/E2E tests are the final story of Phase 4.

**Adaptive rules:**
- Small feature (<=5 atomic tasks): 1-2 phases (Foundation + combined Core)
- Medium feature (6-10 tasks): 3 phases (Foundation + Backend + Frontend)
- Large feature (11-15 tasks): 4-5 phases (+ Integration + Polish)
- **>15 tasks: MUST split into multiple independent features** — each gets its own plan

## Template: Bug

```
Phase 1: Reproduction      → Create minimal reproduction
Phase 2: Root Cause        → Identify exact cause
Phase 3: Fix               → Implement fix with test
Phase 4: Verification      → Confirm fix, check regressions
```

## Template: Refactor

```
Phase 1: Analysis          → Audit current code, identify issues
Phase 2: Preparation       → Add tests for current behavior (safety net)
Phase 3: Migration         → Execute refactor incrementally
Phase 4: Verification      → All tests pass, behavior preserved
Phase 5: Cleanup           → Remove old code, update docs
```

## Template: Performance

```
Phase 1: Benchmark         → Establish baseline metrics
Phase 2: Profile           → Identify hotspots
Phase 3: Optimize          → Implement improvements
Phase 4: Verify            → Measure improvement, check for regressions
```

## Template: Docs

```
Phase 1: Audit             → Review existing docs, identify gaps
Phase 2: Draft             → Write new documentation
Phase 3: Review            → Technical accuracy review
Phase 4: Publish           → Merge, verify rendering
```

## Template: Infra

```
Phase 1: Design            → Architecture, config schema
Phase 2: Implement         → Scripts, configs, pipelines
Phase 3: Validate          → Test in isolated environment
Phase 4: Rollout           → Deploy, monitor, verify
```

## Phase Assignment Rules

Assign atomic tasks to phases following these rules:

1. **Foundation first**: Database schema, shared types, base utilities → Phase 1
2. **API before UI**: Backend endpoints → Phase 2; Frontend pages/components → Phase 3
3. **Test embedded**: Every backend/frontend story MUST include its own unit test as acceptance criteria — testing is not a separate phase
4. **Parallel maximization**: Identify tasks with no inter-dependencies and assign to same phase
5. **Integration immediately after Core**: Phase 4 follows Phase 3 directly — no gap between UI and integration
6. **Polish at end**: Docs, cleanup, performance tweaks, edge cases → Phase 5 only

## Story Granularity Hard Constraints

Every story MUST satisfy ALL of these constraints:

- **≤ 5 acceptance criteria** per story
- **≤ 3 Prisma/data models** per story (split by domain boundary)
- **≤ 1 page/view** per frontend story
- **≤ 2 related API endpoints** per story (1 resource CRUD = 1 story)
- **Migration ≠ Seed**: separate schema creation from seed data into different stories
- **No conjunction merging**: if a criterion contains "及/和/以及/包含/and" → split into separate stories
- **Estimated time ≤ 600s**: if any single criterion would take >5min, the story is too large

### Story Splitting Patterns

| Too Large | Split Into |
|-----------|------------|
| "Create all 8 Prisma models + migration + seed" | US-a: Core schema (3-4 models) → US-b: Remaining schema → US-c: Seed data |
| "Build user management page with list, create, edit forms" | US-a: List page → US-b: Create form → US-c: Edit form |
| "Implement CRUD API for users and roles" | US-a: User CRUD → US-b: Role CRUD |
| "Setup CI pipeline and deploy config and monitoring" | US-a: CI pipeline → US-b: Deploy config → US-c: Monitoring |
