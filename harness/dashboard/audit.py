"""Audit logging for dashboard actions."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def write_audit_log(runtime_dir: Path, action: str, detail: dict[str, Any]) -> None:
    """Write a structured audit event to logs/harness-audit.jsonl."""
    log_dir = runtime_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "harness-audit.jsonl"
    event = {
        "ts": datetime.now().isoformat(),
        "source": "dashboard",
        "action": action,
        "detail": detail,
    }
    try:
        with log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        pass
