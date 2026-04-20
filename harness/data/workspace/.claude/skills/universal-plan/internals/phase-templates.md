# Phase Templates

Select phase template based on requirement type and complexity.

## Template: Feature

```
Phase 1: Infrastructure    → Setup, config, scaffolding (if needed)
Phase 2: Foundation        → Core data model, base API, shared components
Phase 3: Core Features     → Primary user-facing functionality
Phase 4: Secondary         → Supporting features, edge cases
Phase 5: Integration       → Wire everything together
Phase 6: Testing           → Unit, integration, E2E tests
Phase 7: Polish            → Refinement, docs, cleanup
```

**Adaptive rules:**
- Small feature (<=5 atomic tasks): Merge into single phase
- Medium feature (6-15 tasks): Use Phases 2-6
- Large feature (>15 tasks): Full 7 phases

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

1. **Foundation first**: Database schema, shared types, base utilities → Phase 1 or 2
2. **API before UI**: Backend endpoints must be assigned to earlier phases than frontend pages that consume them
3. **Parallel maximization**: Identify tasks with no inter-dependencies and assign to same phase
4. **Testing co-located**: Tests for a feature go in the same phase as the feature, or the next phase
5. **Integration last**: Only after all components are built
6. **Polish at end**: Docs, cleanup, performance tweaks → final phase
