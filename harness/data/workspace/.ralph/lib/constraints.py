"""Constraint engine — loads, filters, and renders behavioral constraints.

Constraints are declared in constraints.yaml as (forbidden, required) pairs.
This module provides:
- Loading and validation via Pydantic
- Filtering by agent type
- Rendering to markdown for prompt injection
- Exporting audit rules for tool_audit.py
- Decay management for crystallized (learned:) rules
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from lib.schemas import (
    AuditRule,
    ConstraintEntry,
    ConstraintsConfig,
)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def load_constraints(path: Path) -> ConstraintsConfig:
    """Load constraints.yaml and validate against schema."""
    return ConstraintsConfig.from_file(path)


# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------


def filter_by_agent(
    constraints: list[ConstraintEntry], agent: str
) -> list[ConstraintEntry]:
    """Return constraints applicable to the given agent.

    A constraint applies if:
    - ``agents`` list is empty (applies to all), OR
    - ``agents`` list contains the agent name, OR
    - ``agents`` list contains ``"all"``
    """
    result: list[ConstraintEntry] = []
    for c in constraints:
        if not c.agents or agent in c.agents or "all" in c.agents:
            result.append(c)
    return result


def filter_critical(
    constraints: list[ConstraintEntry],
) -> list[ConstraintEntry]:
    """Return only constraints marked as critical."""
    return [c for c in constraints if c.critical]


# ---------------------------------------------------------------------------
# Grouping
# ---------------------------------------------------------------------------


def group_by_domain(
    constraints: list[ConstraintEntry],
) -> dict[str, list[ConstraintEntry]]:
    """Group constraints by their ``domain`` field."""
    groups: dict[str, list[ConstraintEntry]] = {}
    for c in constraints:
        domain = c.domain or "general"
        groups.setdefault(domain, []).append(c)
    return groups


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _domain_title(domain: str) -> str:
    """Convert snake_case domain to Title Case heading."""
    return domain.replace("_", " ").title()


def render_constraint_markdown(
    constraints: list[ConstraintEntry],
    title: str | None = None,
    critical_only: bool = False,
) -> str:
    """Render constraints as markdown using (DON'T, DO) format.

    Args:
        constraints: List of constraint entries to render.
        title: Optional section title (ignored when ``critical_only=True``).
        critical_only: If True, only render constraints where ``critical=True``.

    Returns:
        Markdown string ready for prompt injection.
    """
    if critical_only:
        constraints = [c for c in constraints if c.critical]

    if not constraints:
        return ""

    lines: list[str] = []

    if title and not critical_only:
        lines.append(f"## {title}")
        lines.append("")

    grouped = group_by_domain(constraints)

    for domain, domain_constraints in sorted(grouped.items()):
        domain_heading = _domain_title(domain)
        if critical_only:
            # In critical-only mode, flatten all into a single list
            pass
        else:
            lines.append(f"### {domain_heading}")
            lines.append("")

        for c in domain_constraints:
            # Skip stale rules entirely
            if c.decay_status == "stale":
                continue
            # Render decayed rules with reduced emphasis
            if c.decay_status == "decayed":
                lines.append(f"- ~~**DON'T:** {c.forbidden}~~ (rule aging)")
                lines.append(f"- ~~**DO:** {c.required}~~")
                lines.append("")
                continue
            marker = " **(CRITICAL)**" if c.critical else ""
            lines.append(f"- **DON'T:** {c.forbidden}{marker}")
            lines.append(f"- **DO:** {c.required}")
            lines.append("")

    return "\n".join(lines)


def render_critical_reminder(constraints: list[ConstraintEntry]) -> str:
    """Render the tail CRITICAL RULES REMINDER block.

    Returns empty string if no critical constraints apply.
    """
    critical = filter_critical(constraints)
    if not critical:
        return ""

    body = render_constraint_markdown(critical, critical_only=True)
    return (
        "\n---\n\n"
        "# CRITICAL RULES REMINDER\n\n"
        "The following rules are critical to your success. "
        "Read them carefully before proceeding:\n\n"
        f"{body}\n"
    )


# ---------------------------------------------------------------------------
# Audit rule extraction
# ---------------------------------------------------------------------------


def get_audit_rules(config: ConstraintsConfig) -> list[AuditRule]:
    """Extract all audit rules from constraints config.

    Sources (in order):
    1. Standalone ``audit_rules`` section
    2. Per-constraint ``audit`` definitions (pattern + severity inherited from constraint)
    """
    rules: list[AuditRule] = []

    # Standalone audit rules
    rules.extend(config.audit_rules)

    # Per-constraint audit definitions
    for c in config.constraints:
        if c.audit:
            audit = c.audit
            pattern = audit.get("pattern", "")
            if pattern:
                rules.append(
                    AuditRule(
                        id=f"constraint-{c.id}",
                        pattern=pattern,
                        reason=f"[{c.name}] {c.forbidden}",
                        severity=c.severity,  # type: ignore[arg-type]
                    )
                )

    return rules


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def validate_constraints(config: ConstraintsConfig) -> list[str]:
    """Validate constraints config for common issues.

    Returns a list of human-readable warnings (empty if valid).
    """
    warnings: list[str] = []
    seen_ids: set[str] = set()

    for c in config.constraints:
        if c.id in seen_ids:
            warnings.append(f"Duplicate constraint id: {c.id}")
        seen_ids.add(c.id)

        if not c.forbidden.strip():
            warnings.append(f"Constraint {c.id} has empty 'forbidden'")
        if not c.required.strip():
            warnings.append(f"Constraint {c.id} has empty 'required'")
        if c.forbidden.strip().lower() == c.required.strip().lower():
            warnings.append(f"Constraint {c.id}: forbidden and required are identical")

    seen_audit_ids: set[str] = set()
    for r in config.audit_rules:
        if r.id in seen_audit_ids:
            warnings.append(f"Duplicate audit rule id: {r.id}")
        seen_audit_ids.add(r.id)
        if not r.pattern.strip():
            warnings.append(f"Audit rule {r.id} has empty pattern")

    return warnings


# ---------------------------------------------------------------------------
# Overseer alert → constraint mapping
# ---------------------------------------------------------------------------

# Maps overseer alert types to constraint IDs in the recovery_strategy domain.
# This ensures overseer alerts carry the correct "DO" guidance from constraints.yaml.
_ALERT_TO_CONSTRAINT: dict[str, str] = {
    "stuck_story": "rs-remaining-low",
    "story_too_large": "rs-timeout",
    "spinning": "rs-idle-loop",
    "timeout_escalation": "rs-timeout",
    "memory_danger": "rs-oom-kill",
    "memory_pressure": "rs-oom-kill",
    "phase_incomplete": "rs-remaining-last",
}


def get_suggested_action(
    alert_type: str,
    constraints: list[ConstraintEntry],
    fallback: str = "",
) -> str:
    """Look up the ``required`` text for an overseer alert type.

    Args:
        alert_type: The overseer alert type (e.g. ``"stuck_story"``).
        constraints: List of loaded constraint entries.
        fallback: Text to return if no matching constraint is found.

    Returns:
        The ``required`` field of the matching constraint, or ``fallback``.
    """
    constraint_id = _ALERT_TO_CONSTRAINT.get(alert_type)
    if not constraint_id:
        return fallback

    for c in constraints:
        if c.id == constraint_id:
            return c.required

    return fallback


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def discover_constraints_path(templates_dir: Path | None = None) -> Path | None:
    """Attempt to discover the constraints.yaml path.

    Resolution order:
    1. ``RALPH_CONSTRAINTS_PATH`` environment variable
    2. ``templates_dir / "constraints.yaml"`` if provided
    3. Parent of the current file (``.ralph/``) if inside a standard layout
    """
    import os

    env_path = os.environ.get("RALPH_CONSTRAINTS_PATH")
    if env_path:
        p = Path(env_path)
        if p.exists():
            return p

    if templates_dir:
        p = templates_dir / "constraints.yaml"
        if p.exists():
            return p

    # Heuristic: if this file is in .ralph/lib/, constraints.yaml is sibling
    this_file = Path(__file__).resolve()
    if this_file.parent.name == "lib" and this_file.parent.parent.name == ".ralph":
        p = this_file.parent.parent / "constraints.yaml"
        if p.exists():
            return p

    return None


# ---------------------------------------------------------------------------
# Constraint decay management
# ---------------------------------------------------------------------------


def _estimate_rule_age_days(rule_id: str) -> int:
    """Estimate age from rule ID containing date (e.g., learned-import_error-20260401)."""
    parts = rule_id.split("-")
    for part in parts:
        if len(part) == 8 and part.isdigit():
            try:
                created = datetime.strptime(part, "%Y%m%d")
                return (datetime.now() - created).days
            except ValueError:
                continue
    return 999


def record_constraint_hit(constraints_path: Path, rule_id: str) -> None:
    """Increment hit_count and update last_hit for a crystallized rule."""
    if os.environ.get("RALPH_CONSTRAINT_DECAY", "true").lower() in ("false", "0", "no"):
        return

    config = load_constraints(constraints_path)
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    for c in config.constraints:
        if c.id == rule_id:
            c.hit_count += 1
            c.last_hit = now_iso
            break

    config.to_file(constraints_path)


def decay_constraints(constraints_path: Path) -> dict[str, int]:
    """Apply decay logic to crystallized rules in constraints.yaml.

    Rules >30 days since last_hit get decay_status='decayed'.
    Rules >90 days since last_hit get decay_status='stale'.

    Returns counts: {"decayed": N, "stale": M}.
    """
    if os.environ.get("RALPH_CONSTRAINT_DECAY", "true").lower() in ("false", "0", "no"):
        return {"decayed": 0, "stale": 0}

    config = load_constraints(constraints_path)
    now = datetime.now()
    decayed_count = 0
    stale_count = 0

    for c in config.constraints:
        if not c.domain.startswith("learned:"):
            continue

        if c.last_hit:
            try:
                last_hit_dt = datetime.fromisoformat(c.last_hit)
                age_days = (now - last_hit_dt).days
            except (ValueError, TypeError):
                age_days = 999
        else:
            age_days = _estimate_rule_age_days(c.id)

        if age_days > 90:
            if c.decay_status != "stale":
                c.decay_status = "stale"
                stale_count += 1
        elif age_days > 30:
            if c.decay_status != "decayed":
                c.decay_status = "decayed"
                decayed_count += 1

    if decayed_count > 0 or stale_count > 0:
        config.to_file(constraints_path)

    return {"decayed": decayed_count, "stale": stale_count}
