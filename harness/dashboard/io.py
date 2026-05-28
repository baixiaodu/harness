"""Low-level file I/O helpers for dashboard state files."""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
from typing import Any, Callable


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def read_text(path: Path, default: str = "") -> str:
    if not path.exists():
        return default
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return default


def locked_write_json(path: Path, updater: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Read JSON, apply updater under flock, and write back atomically.

    Compatible with bash flock used by ralph.sh / overseer.
    """
    lock_file = path.with_suffix(path.suffix + ".lock")
    data: dict[str, Any] = {}
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        updater(data)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.rename(path)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    return data


def list_files(dir_path: Path, pattern: str = "*") -> list[dict[str, str]]:
    if not dir_path.is_dir():
        return []
    files = []
    for f in sorted(dir_path.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.is_file():
            files.append({
                "name": f.name,
                "path": str(f),
                "size": f.stat().st_size,
                "mtime": f.stat().st_mtime,
            })
    return files
