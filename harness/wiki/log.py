"""Wiki log operations — append entries, rotate when oversized."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path


def append_log(
    log_path: Path,
    operation: str,
    pages: list[str],
    sources: list[str],
    summary: str,
    **extra: str,
) -> None:
    """Append an operation entry to wiki/log.md."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pages_str = ", ".join(pages) if pages else "none"
    sources_str = ", ".join(sources) if sources else "[]"

    lines = [
        f"## [{operation}] — {now}",
        f"- **Pages**: {pages_str}",
        f"- **Sources**: {sources_str}",
    ]
    for key, val in extra.items():
        lines.append(f"- **{key}**: {val}")
    lines.append(f"- **Summary**: {summary}")
    lines.append("")

    entry = "\n".join(lines)

    if log_path.exists():
        existing = log_path.read_text(encoding="utf-8")
        if not existing.endswith("\n"):
            existing += "\n"
        log_path.write_text(existing + entry, encoding="utf-8")
    else:
        header = "# Wiki Operation Log\n\n"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(header + entry, encoding="utf-8")


def rotate_log(log_path: Path, max_entries: int = 200) -> bool:
    """Trim log to last max_entries if exceeded. Returns True if trimmed."""
    if not log_path.exists():
        return False

    text = log_path.read_text(encoding="utf-8")
    entries = re.findall(r"(^## \[.*?)(?=^## \[|\Z)", text, re.MULTILINE | re.DOTALL)

    if len(entries) <= max_entries:
        return False

    header_match = re.match(r"^(.*?)(?=^## \[)", text, re.MULTILINE | re.DOTALL)
    header = header_match.group(1) if header_match else "# Wiki Operation Log\n\n"
    kept = entries[-max_entries:]
    log_path.write_text(header + "".join(kept), encoding="utf-8")
    return True


def last_operation_date(log_path: Path, operation: str) -> str | None:
    """Find the date of the last operation of given type. Returns YYYY-MM-DD or None."""
    if not log_path.exists():
        return None

    pattern = re.compile(rf"^## \[{re.escape(operation)}\]\s+—\s+(\d{{4}}-\d{{2}}-\d{{2}})", re.MULTILINE)
    matches = pattern.findall(log_path.read_text(encoding="utf-8"))
    return matches[-1] if matches else None
