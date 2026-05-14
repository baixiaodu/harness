# Phase Templates

Phase count and story grouping are now computed algorithmically by `adaptive_compute_phases`. Templates below are conceptual guides — the algorithm handles the actual assignment.

**Phase count is determined by:**
- Story count (base: ≤3→1, ≤5→2, ≤10→3, ≤15→4, else 5+(n-15)//5)
- Total complexity score (+1 for >15, +2 for >30)
- Longest dependency chain (≥ chain length + 1)
- Type diversity (+1 for 4+ story types)

**Story grouping uses:**
- Topological sort (Kahn's algorithm) — respects dependency order
- Dependency layers — same-layer stories grouped together
- Complexity budget (default 20.0 per phase) — splits when exceeded
- Type boundaries — backend→frontend transitions force phase splits
- Small-phase merging — single XS/S stories merge with predecessors

## Template: Feature

**Adaptive phase generation** — the algorithm produces the right number of phases:

```
Foundation → Core Backend → Core Frontend → Integration → Polish
```

**Story assignment rules** (used by algorithm as hints):
- **Layer 0**: Data model, shared types, base config, scaffolding (type: backend/infra)
- **Layer 1+**: API endpoints, business logic, auth (type: backend)
- **Parallel (same layer)**: UI components, pages (type: frontend) — grouped with same-layer backend when budget allows
- **Final layers**: E2E tests, integration wiring (type: integration/test)
- **Last**: Docs, cleanup, performance (type: docs/config)

**Testing is embedded — NOT a separate phase.** Every backend and frontend story includes its own unit tests.

**Complexity guidelines per story:**
- XS (0.25): Simple config change, one-line fix
- S (0.5): Single endpoint, simple component
- M (1.0): CRUD endpoint, form component, Prisma model
- L (2.0): Multi-endpoint feature, complex page with state
- XL (4.0): Full subsystem, auth flow, multi-page wizard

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

## Phase Assignment Rules (Algorithm Hints)

The adaptive algorithm handles actual assignment. These rules inform story metadata:

1. **Foundation first**: Database schema, shared types, base utilities → depends_on: []
2. **API before UI**: Backend endpoints → depends_on: [foundation-stories]; Frontend pages → depends_on: [api-stories]
3. **Test embedded**: Every backend/frontend story MUST include its own unit test as acceptance criteria — testing is not a separate phase
4. **Parallel maximization**: Stories with no inter-dependencies at the same layer are grouped together
5. **Integration immediately after Core**: E2E stories depend on both backend and frontend stories
6. **Polish at end**: Docs/cleanup stories depend on all prior stories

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
