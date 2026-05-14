"""Adaptive phase generation — algorithmic phase count and dependency-driven grouping.

Replaces fixed-template phase assignment with topological sort + complexity
budget enforcement + type-boundary detection.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from lib.schemas import COMPLEXITY_SCORE, ManifestPhase, PlannedStory, StoryType

if TYPE_CHECKING:
    pass


def compute_phase_count(
    stories: list[PlannedStory],
    dependency_graph: dict[str, list[str]],
) -> int:
    """Compute the optimal number of phases for a given story set.

    Returns an integer in [1, 12].
    """
    n = len(stories)
    if n == 0:
        return 1

    # Base count from story volume
    if n <= 3:
        base = 1
    elif n <= 5:
        base = 2
    elif n <= 10:
        base = 3
    elif n <= 15:
        base = 4
    else:
        base = 5 + (n - 15) // 5

    # Adjust for total complexity
    total_complexity = sum(s.complexity_score for s in stories)
    if total_complexity > 30:
        base += 2
    elif total_complexity > 15:
        base += 1

    # Ensure at least longest dependency chain + 1
    max_depth = _max_dependency_depth(dependency_graph)
    if max_depth > 0:
        base = max(base, max_depth + 1)

    # Mixed stack: 4+ story types
    types = {s.type for s in stories if isinstance(s.type, (str, StoryType))}
    types = {t if isinstance(t, str) else t.value for t in types}
    if len(types) >= 4:
        base += 1

    return max(1, min(base, 12))


def group_stories_into_phases(
    stories: list[PlannedStory],
    dependency_graph: dict[str, list[str]],
    complexity_budget: float = 20.0,
    project_name: str = "",
) -> list[ManifestPhase]:
    """Group stories into phases using topological order and constraints.

    Algorithm:
    1. Topological sort (Kahn's algorithm)
    2. Compute dependency layer per story
    3. Group by layers, splitting on budget/type-boundary/layer change
    4. Merge single-story low-complexity phases with predecessors
    5. Auto-generate phase titles
    """
    if not stories:
        return []

    # Build story lookup
    story_map: dict[str, PlannedStory] = {s.id: s for s in stories}

    # 1. Topological sort
    ordered_ids = _topological_sort(stories, dependency_graph)

    # 2. Compute dependency layers
    layers = _compute_dependency_layers(ordered_ids, dependency_graph)

    # 3. Group into raw phases
    raw_phases: list[list[str]] = []
    current_group: list[str] = []
    current_budget: float = 0.0
    current_layer: int = -1

    for sid in ordered_ids:
        story = story_map.get(sid)
        if story is None:
            continue
        story_layer = layers.get(sid, 0)
        story_score = story.complexity_score

        should_split = False

        # Split when layer changes and we have accumulated tasks
        if current_layer >= 0 and story_layer != current_layer and current_group:
            should_split = True

        # Split when budget would be exceeded
        if current_group and current_budget + story_score > complexity_budget:
            should_split = True

        # Split on type boundary (backend→frontend transition)
        if current_group and current_budget > 0:
            prev = story_map.get(current_group[-1])
            if prev and _is_type_boundary(prev, story):
                should_split = True

        if should_split and current_group:
            raw_phases.append(current_group)
            current_group = []
            current_budget = 0.0
            current_layer = -1

        current_group.append(sid)
        current_budget += story_score
        current_layer = story_layer

    if current_group:
        raw_phases.append(current_group)

    # 4. Merge single-story low-complexity phases with predecessors
    raw_phases = _merge_small_phases(raw_phases, story_map, complexity_budget)

    # 5. Build ManifestPhase objects
    manifest_phases: list[ManifestPhase] = []
    for i, group in enumerate(raw_phases):
        phase = _build_phase(
            phase_num=i + 1,
            story_ids=group,
            story_map=story_map,
            layers=layers,
            project_name=project_name,
        )
        manifest_phases.append(phase)

    return manifest_phases


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def _topological_sort(
    stories: list[PlannedStory],
    dependency_graph: dict[str, list[str]],
) -> list[str]:
    """Kahn's algorithm — returns story IDs in topological order."""
    story_ids = {s.id for s in stories}

    # Build in-degree map and adjacency list
    in_degree: dict[str, int] = {sid: 0 for sid in story_ids}
    adj: dict[str, list[str]] = {sid: [] for sid in story_ids}

    for sid in story_ids:
        deps = dependency_graph.get(sid, [])
        for dep in deps:
            if dep in story_ids:
                adj.setdefault(dep, []).append(sid)
                in_degree[sid] = in_degree.get(sid, 0) + 1

    # Start with zero in-degree nodes, sorted for stability
    queue: deque[str] = deque(
        sorted(sid for sid in story_ids if in_degree.get(sid, 0) == 0)
    )
    result: list[str] = []

    while queue:
        sid = queue.popleft()
        result.append(sid)
        for neighbor in adj.get(sid, []):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    # If there are cycles or missing stories, append remaining in sorted order
    remaining = sorted(story_ids - set(result))
    result.extend(remaining)

    return result


def _compute_dependency_layers(
    ordered_ids: list[str],
    dependency_graph: dict[str, list[str]],
) -> dict[str, int]:
    """Compute the longest path from any source node for each story.

    A story with no dependencies has layer 0.
    A story depending on layer-N stories has layer N+1.
    """
    layers: dict[str, int] = {}

    for sid in ordered_ids:
        deps = dependency_graph.get(sid, [])
        if not deps or all(d not in layers for d in deps):
            layers[sid] = 0
        else:
            max_dep_layer = max((layers.get(d, 0) for d in deps), default=0)
            layers[sid] = max_dep_layer + 1

    return layers


def _max_dependency_depth(dependency_graph: dict[str, list[str]]) -> int:
    """Return the length of the longest dependency chain."""
    if not dependency_graph:
        return 0

    all_ids = set(dependency_graph.keys())
    for deps in dependency_graph.values():
        all_ids.update(deps)

    # Compute layers for all nodes
    memo: dict[str, int] = {}

    def depth(node: str, visited: set[str]) -> int:
        if node in visited:
            return 0  # cycle detected, break
        if node in memo:
            return memo[node]
        deps = dependency_graph.get(node, [])
        if not deps:
            memo[node] = 0
            return 0
        max_d = 0
        for d in deps:
            max_d = max(max_d, 1 + depth(d, visited | {node}))
        memo[node] = max_d
        return max_d

    return max((depth(nid, set()) for nid in all_ids), default=0)


def _is_type_boundary(prev: PlannedStory, current: PlannedStory) -> bool:
    """Detect backend→frontend or similar type transitions."""
    boundary_pairs = {
        ("backend", "frontend"),
        ("infra", "backend"),
        ("infra", "frontend"),
        ("backend", "integration"),
    }
    ptype = prev.type.value if isinstance(prev.type, StoryType) else prev.type
    ctype = current.type.value if isinstance(current.type, StoryType) else current.type
    return (ptype, ctype) in boundary_pairs


def _build_phase(
    phase_num: int,
    story_ids: list[str],
    story_map: dict[str, PlannedStory],
    layers: dict[str, int],
    project_name: str = "",
) -> ManifestPhase:
    """Build a ManifestPhase from a group of story IDs."""
    stories_in_phase = [story_map[sid] for sid in story_ids if sid in story_map]
    budget_used = sum(s.complexity_score for s in stories_in_phase)
    max_layer = max((layers.get(sid, 0) for sid in story_ids), default=0)

    # Auto-generate title from predominant story types
    type_counts: dict[str, int] = {}
    for s in stories_in_phase:
        t = s.type.value if isinstance(s.type, StoryType) else s.type
        type_counts[t] = type_counts.get(t, 0) + 1
    dominant = sorted(type_counts.items(), key=lambda x: -x[1])
    primary_type = dominant[0][0].capitalize() if dominant else "General"

    title = f"Phase {phase_num}: {primary_type} — {stories_in_phase[0].title if stories_in_phase else 'Foundation'}"

    return ManifestPhase(
        number=phase_num,
        title=title,
        plan_file=f"phase-{phase_num}-plan.md",
        tasks=story_ids,
        branch_name=f"feat/phase{phase_num}-{project_name or 'unknown'}",
        description=f"{primary_type} phase with {len(story_ids)} stories",
        complexity_budget_used=round(budget_used, 2),
        dependency_layer=max_layer,
    )


def _merge_small_phases(
    raw_phases: list[list[str]],
    story_map: dict[str, PlannedStory],
    budget: float,
) -> list[list[str]]:
    """Merge single-story phases with low complexity into predecessors."""
    if len(raw_phases) <= 1:
        return raw_phases

    merged: list[list[str]] = []
    for i, group in enumerate(raw_phases):
        if len(group) == 1 and merged:
            story = story_map.get(group[0])
            if story and story.complexity_score <= 0.5:
                # Check if merging would fit in budget
                prev_budget = sum(
                    story_map.get(sid, PlannedStory(id=sid)).complexity_score
                    for sid in merged[-1]
                )
                if prev_budget + story.complexity_score <= budget * 1.2:
                    merged[-1].extend(group)
                    continue
        merged.append(group)

    return merged
