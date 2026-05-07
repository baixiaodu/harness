"""Architecture Layer Guard — enforce import boundaries between code layers.

Checks changed files against layer rules defined in constraints.yaml.
When a file in one layer imports from a forbidden layer, the commit is
blocked and a hint is injected into the next iteration's prompt.

Layer rules are opt-in: an empty ``layer_rules:`` section means no checks.
"""

from __future__ import annotations

import re
from fnmatch import fnmatch
from pathlib import Path

from lib.schemas import LayerCheckResult, LayerRule, LayerViolation

# Regex patterns for extracting import specifiers
_JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:.*?)\s+from\s+['"]([^'"]+)['"]"""
    r"""|require\(\s*['"]([^'"]+)['"]\s*\))""",
)
_PY_IMPORT_RE = re.compile(
    r"""(?:^import\s+(\S+)"""
    r"""|^from\s+(\S+)\s+import)""",
    re.MULTILINE,
)


def _parse_imports(file_path: Path) -> list[str]:
    """Extract import specifiers from a source file."""
    suffix = file_path.suffix.lower()
    if suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
        lang = "js"
    elif suffix in (".py",):
        lang = "py"
    else:
        return []

    try:
        text = file_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []

    specs: list[str] = []
    if lang == "js":
        for m in _JS_IMPORT_RE.finditer(text):
            spec = m.group(1) or m.group(2) or ""
            if spec:
                specs.append(spec)
    else:
        for m in _PY_IMPORT_RE.finditer(text):
            spec = m.group(1) or m.group(2) or ""
            if spec:
                specs.append(spec)
    return specs


def _resolve_import(
    import_spec: str,
    source_file: Path,
    project_dir: Path,
) -> Path | None:
    """Resolve an import specifier to a file path within the project."""
    if not import_spec.startswith("."):
        # Non-relative import — skip (could be node_modules or stdlib)
        return None

    base = source_file.parent
    resolved = (base / import_spec).resolve()

    # Add common extensions
    for ext in ("", ".ts", ".tsx", ".js", ".jsx", ".py", "/index.ts", "/index.js"):
        candidate = Path(str(resolved) + ext)
        if candidate.exists() and str(candidate).startswith(str(project_dir.resolve())):
            return candidate.relative_to(project_dir.resolve())

    return None


def _match_layer(file_path: str, pattern: str) -> bool:
    """Match file path against a glob pattern."""
    return fnmatch(file_path, pattern)


def check_layer_violations(
    project_dir: Path,
    changed_files: list[str],
    layer_rules: list[LayerRule],
) -> LayerCheckResult:
    """Check changed files for architectural layer violations."""
    if not layer_rules or not changed_files:
        return LayerCheckResult(clean=True, violations=[], summary="No rules or files to check")

    violations: list[LayerViolation] = []

    for file_str in changed_files:
        file_path = project_dir / file_str
        if not file_path.exists():
            continue

        # Determine which layer this file belongs to
        matched_rule: LayerRule | None = None
        for rule in layer_rules:
            if _match_layer(file_str, rule.from_pattern):
                matched_rule = rule
                break

        if not matched_rule:
            continue

        # Parse imports and check against forbidden layers
        imports = _parse_imports(file_path)
        for imp_spec in imports:
            resolved = _resolve_import(imp_spec, file_path, project_dir)
            if resolved is None:
                continue

            resolved_str = str(resolved)
            for to_pattern in matched_rule.to_patterns:
                if _match_layer(resolved_str, to_pattern):
                    violations.append(
                        LayerViolation(
                            file=file_str,
                            layer=matched_rule.from_pattern,
                            forbidden_import=imp_spec,
                            import_resolves_to=resolved_str,
                            rule_description=matched_rule.description,
                        )
                    )

    summary = f"{len(violations)} violation(s) found" if violations else "All checks passed"
    return LayerCheckResult(
        clean=len(violations) == 0,
        violations=violations,
        summary=summary,
    )
