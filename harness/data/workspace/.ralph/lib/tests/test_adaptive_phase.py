"""Tests for adaptive phase generation algorithm."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from lib.adaptive_phase import (
    _build_phase,
    _compute_dependency_layers,
    _is_type_boundary,
    _max_dependency_depth,
    _merge_small_phases,
    _topological_sort,
    compute_phase_count,
    group_stories_into_phases,
)
from lib.schemas import COMPLEXITY_SCORE, PlannedStory


def _make_story(
    sid: str,
    title: str = "",
    story_type: str = "backend",
    complexity: str = "M",
    depends_on: list[str] = None,
) -> PlannedStory:
    return PlannedStory(
        id=sid,
        title=title or f"Story {sid}",
        type=story_type,
        complexity=complexity,
        depends_on=depends_on or [],
    )


class TestComputePhaseCount:
    def test_empty_returns_1(self):
        assert compute_phase_count([], {}) == 1

    def test_small_3_stories(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 4)]
        assert compute_phase_count(stories, {}) == 1

    def test_medium_8_stories(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 9)]
        assert compute_phase_count(stories, {}) == 3

    def test_large_15_stories(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 16)]
        assert compute_phase_count(stories, {}) <= 5

    def test_xlarge_20_stories(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 21)]
        # 5 + (20-15)//5 = 6, no complexity adjustment needed
        count = compute_phase_count(stories, {})
        assert count >= 5

    def test_high_complexity_adjusts_up(self):
        stories = [_make_story(f"US-{i:03d}", complexity="XL") for i in range(1, 9)]
        # 8 XL stories = 8 * 4.0 = 32 complexity → +2
        count = compute_phase_count(stories, {})
        # base=3 + 2 (complexity>30) = 5
        assert count >= 5

    def test_dependency_chain_minimum(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 9)]
        deps = {}
        for i in range(2, 9):
            deps[f"US-{i:03d}"] = [f"US-{i-1:03d}"]
        # 7-length chain → need at least 8 phases
        count = compute_phase_count(stories, deps)
        assert count >= 7

    def test_mixed_stack_adjusts_up(self):
        stories = [
            _make_story("US-001", story_type="backend"),
            _make_story("US-002", story_type="frontend"),
            _make_story("US-003", story_type="test"),
            _make_story("US-004", story_type="infra"),
            _make_story("US-005", story_type="docs"),
        ]
        count = compute_phase_count(stories, {})
        # base=2 + 1 (mixed stack) = 3
        assert count >= 3

    def test_clamped_to_12(self):
        # 100 stories → very high base count
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 101)]
        count = compute_phase_count(stories, {})
        assert count <= 12


class TestTopologicalSort:
    def test_simple_linear(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 5)]
        deps = {"US-002": ["US-001"], "US-003": ["US-002"], "US-004": ["US-003"]}
        result = _topological_sort(stories, deps)
        assert result == ["US-001", "US-002", "US-003", "US-004"]

    def test_diamond_dependency(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 5)]
        deps = {"US-002": ["US-001"], "US-003": ["US-001"], "US-004": ["US-002", "US-003"]}
        result = _topological_sort(stories, deps)
        # US-001 first, then US-002/US-003 (either order), US-004 last
        assert result[0] == "US-001"
        assert result[-1] == "US-004"
        assert set(result[1:3]) == {"US-002", "US-003"}

    def test_independent_parallel(self):
        stories = [_make_story(f"US-{i:03d}") for i in range(1, 4)]
        result = _topological_sort(stories, {})
        assert len(result) == 3

    def test_missing_from_graph(self):
        stories = [_make_story("US-001")]
        result = _topological_sort(stories, {})
        assert result == ["US-001"]


class TestDependencyLayers:
    def test_linear_chain(self):
        ids = ["US-001", "US-002", "US-003"]
        deps = {"US-002": ["US-001"], "US-003": ["US-002"]}
        layers = _compute_dependency_layers(ids, deps)
        assert layers["US-001"] == 0
        assert layers["US-002"] == 1
        assert layers["US-003"] == 2

    def test_parallel_deps(self):
        ids = ["US-001", "US-002", "US-003"]
        deps = {"US-002": ["US-001"], "US-003": ["US-001"]}
        layers = _compute_dependency_layers(ids, deps)
        assert layers["US-001"] == 0
        assert layers["US-002"] == 1
        assert layers["US-003"] == 1

    def test_no_deps(self):
        ids = ["US-001", "US-002"]
        layers = _compute_dependency_layers(ids, {})
        assert layers["US-001"] == 0
        assert layers["US-002"] == 0


class TestMaxDependencyDepth:
    def test_empty(self):
        assert _max_dependency_depth({}) == 0

    def test_chain_of_4(self):
        deps = {"US-004": ["US-003"], "US-003": ["US-002"], "US-002": ["US-001"]}
        assert _max_dependency_depth(deps) == 3

    def test_diamond(self):
        deps = {"US-002": ["US-001"], "US-003": ["US-001"], "US-004": ["US-002", "US-003"]}
        assert _max_dependency_depth(deps) == 2

    def test_cycle_handled(self):
        deps = {"US-001": ["US-002"], "US-002": ["US-001"]}
        # Should not loop forever
        result = _max_dependency_depth(deps)
        assert isinstance(result, int)


class TestTypeBoundary:
    def test_backend_to_frontend(self):
        prev = _make_story("US-001", story_type="backend")
        curr = _make_story("US-002", story_type="frontend")
        assert _is_type_boundary(prev, curr) is True

    def test_backend_to_backend(self):
        prev = _make_story("US-001", story_type="backend")
        curr = _make_story("US-002", story_type="backend")
        assert _is_type_boundary(prev, curr) is False

    def test_frontend_to_test(self):
        prev = _make_story("US-001", story_type="frontend")
        curr = _make_story("US-002", story_type="test")
        assert _is_type_boundary(prev, curr) is False


class TestGroupStories:
    def test_empty(self):
        result = group_stories_into_phases([], {})
        assert result == []

    def test_single_story(self):
        stories = [_make_story("US-001")]
        result = group_stories_into_phases(stories, {})
        assert len(result) == 1
        assert result[0].tasks == ["US-001"]

    def test_parallel_stories_grouped(self):
        stories = [
            _make_story("US-001", story_type="backend"),
            _make_story("US-002", story_type="backend"),
            _make_story("US-003", story_type="backend"),
        ]
        result = group_stories_into_phases(stories, {})
        # All 3 M-size stories = 3.0 budget → should fit in 1 phase
        assert len(result) == 1
        assert set(result[0].tasks) == {"US-001", "US-002", "US-003"}

    def test_dependency_chain_splits(self):
        stories = [
            _make_story("US-001", story_type="backend", complexity="L"),
            _make_story("US-002", story_type="backend", complexity="L", depends_on=["US-001"]),
            _make_story("US-003", story_type="frontend", complexity="L", depends_on=["US-002"]),
        ]
        deps = {"US-002": ["US-001"], "US-003": ["US-002"]}
        result = group_stories_into_phases(stories, deps)
        # L=2.0 each, layers 0→1→2, type boundary backend→frontend → separate phases
        assert len(result) >= 2

    def test_complexity_budget_split(self):
        stories = [_make_story(f"US-{i:03d}", complexity="XL") for i in range(1, 8)]
        # 7 XL stories = 7 * 4.0 = 28 >> 20 budget
        result = group_stories_into_phases(stories, {}, complexity_budget=20.0)
        # Should split into multiple phases
        assert len(result) >= 2

    def test_type_boundary_separates(self):
        stories = [
            _make_story("US-001", story_type="backend", complexity="L"),
            _make_story("US-002", story_type="backend", complexity="M"),
            _make_story("US-003", story_type="frontend", complexity="M"),
        ]
        result = group_stories_into_phases(stories, {}, complexity_budget=20.0)
        # backend→frontend boundary should cause split
        has_backend_phase = any(
            all(
                s.type.value == "backend"
                for s in [stories[0]]
                if s.id in p.tasks
            )
            for p in result
        )
        assert len(result) >= 2


class TestMergeSmallPhases:
    def test_xs_story_merged(self):
        smap = {
            "US-001": _make_story("US-001", complexity="M"),
            "US-002": _make_story("US-002", complexity="XS"),
        }
        raw = [["US-001"], ["US-002"]]
        merged = _merge_small_phases(raw, smap, 20.0)
        # XS story should merge into predecessor
        assert len(merged) == 1
        assert "US-002" in merged[0]

    def test_m_story_not_merged(self):
        smap = {
            "US-001": _make_story("US-001", complexity="M"),
            "US-002": _make_story("US-002", complexity="M"),
        }
        raw = [["US-001"], ["US-002"]]
        merged = _merge_small_phases(raw, smap, 20.0)
        # M story (1.0 > 0.5) should NOT be merged
        assert len(merged) == 2

    def test_budget_overflow_prevents_merge(self):
        smap = {
            "US-001": _make_story("US-001", complexity="XL"),
            "US-002": _make_story("US-002", complexity="XS"),
        }
        raw = [["US-001"], ["US-002"]]
        # XL=4.0 + XS=0.25 = 4.25, budget 3.0 * 1.2 = 3.6, won't fit
        merged = _merge_small_phases(raw, smap, 3.0)
        assert len(merged) == 2


class TestBuildPhase:
    def test_basic_phase(self):
        smap = {"US-001": _make_story("US-001", "Create API", "backend", "M")}
        layers = {"US-001": 0}
        phase = _build_phase(1, ["US-001"], smap, layers, "test")
        assert phase.number == 1
        assert phase.tasks == ["US-001"]
        assert phase.complexity_budget_used == 1.0
        assert phase.dependency_layer == 0
        assert "Backend" in phase.title

    def test_phase_numbering(self):
        smap = {f"US-{i:03d}": _make_story(f"US-{i:03d}") for i in range(1, 4)}
        layers = {"US-001": 0, "US-002": 0, "US-003": 1}
        phase = _build_phase(3, ["US-001", "US-002", "US-003"], smap, layers, "myapp")
        assert phase.number == 3
        assert phase.plan_file == "phase-3-plan.md"
        assert "myapp" in phase.branch_name


class TestComplexityScores:
    def test_score_mapping(self):
        assert COMPLEXITY_SCORE["XS"] == 0.25
        assert COMPLEXITY_SCORE["S"] == 0.5
        assert COMPLEXITY_SCORE["M"] == 1.0
        assert COMPLEXITY_SCORE["L"] == 2.0
        assert COMPLEXITY_SCORE["XL"] == 4.0

    def test_auto_score_from_complexity(self):
        s = PlannedStory(id="US-001", title="Test", complexity="XS")
        assert s.complexity_score == 0.25
        s2 = PlannedStory(id="US-002", title="Test", complexity="XL")
        assert s2.complexity_score == 4.0


class TestCliIntegration:
    def test_adaptive_compute_phases_end_to_end(self):
        from lib.cli import _cmd_adaptive_compute_phases

        manifest = {
            "version": 2,
            "project": "e2e-test",
            "totalPhases": 0,
            "phases": [],
            "stories": [
                {
                    "id": "US-001", "title": "Setup", "type": "backend",
                    "complexity": "M", "dependsOn": [], "acceptanceCriteria": ["Setup project"],
                },
                {
                    "id": "US-002", "title": "API", "type": "backend",
                    "complexity": "L", "dependsOn": ["US-001"], "acceptanceCriteria": ["Build API"],
                },
                {
                    "id": "US-003", "title": "Frontend", "type": "frontend",
                    "complexity": "L", "dependsOn": ["US-002"], "acceptanceCriteria": ["Build UI"],
                },
            ],
            "dependencyGraph": {
                "US-001": [], "US-002": ["US-001"], "US-003": ["US-002"],
            },
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            manifest_path = Path(tmpdir) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2))

            result = _cmd_adaptive_compute_phases(manifest_path, {})
            assert result["totalPhases"] >= 2

            # Verify phase files exist
            plan_files = list(Path(tmpdir).glob("phase-*-plan.md"))
            assert len(plan_files) == result["totalPhases"]

            # Verify updated manifest
            updated = json.loads(manifest_path.read_text())
            assert updated["totalPhases"] == result["totalPhases"]
            assert len(updated["phases"]) == result["totalPhases"]

    def test_adaptive_analyze_plan(self):
        from lib.cli import _cmd_adaptive_analyze_plan

        content = """# Phase 1: Foundation

branch: feat/phase1-test

---
complexity: L
type: backend
---
## US-001: Create schema
- Setup database
- Create migrations

## US-002: Build API
- REST endpoints
"""

        with tempfile.TemporaryDirectory() as tmpdir:
            plan_path = Path(tmpdir) / "phase-1-plan.md"
            plan_path.write_text(content)

            result = _cmd_adaptive_analyze_plan(plan_path, {"phase_num": 1, "total_phases": 3})
            assert result["storyCount"] >= 2
            # US-001 should have frontmatter metadata
            us001 = [s for s in result["stories"] if s["id"] == "US-001"]
            assert len(us001) == 1
            assert us001[0].get("complexity") == "L"
            assert us001[0].get("type") == "backend"


class TestBackwardCompat:
    def test_old_format_no_frontmatter(self):
        """Phase plan without frontmatter still parses correctly."""
        from lib.project import convert_plan_to_prd

        content = """# Phase 1: Simple

## US-001: Simple story
- Do one thing
- Do another thing
"""

        with tempfile.TemporaryDirectory() as tmpdir:
            plan_path = Path(tmpdir) / "phase-1-plan.md"
            plan_path.write_text(content)
            result = convert_plan_to_prd(plan_path, 1, 2, "test")
            assert len(result["userStories"]) >= 1
            us001 = result["userStories"][0]
            assert us001["id"] == "US-001"
            assert us001["passes"] is False

    def test_v1_manifest_upgrade_path(self):
        """Manifest v1 is upgraded to v2 by the CLI command before validation."""
        import json as _json
        from lib.cli import _cmd_adaptive_compute_phases

        v1 = {
            "version": 1,
            "project": "old-project",
            "totalPhases": 3,
            "phases": [
                {"number": 1, "title": "Phase 1", "planFile": "phase-1-plan.md", "tasks": ["US-001"]}
            ],
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            manifest_path = Path(tmpdir) / "manifest.json"
            manifest_path.write_text(_json.dumps(v1, indent=2))

            # v1 without stories → returns empty phases (no stories to group)
            result = _cmd_adaptive_compute_phases(manifest_path, {})
            assert result["totalPhases"] == 0
            # File upgraded to v2 format
            updated = _json.loads(manifest_path.read_text())
            assert updated["version"] == 2
