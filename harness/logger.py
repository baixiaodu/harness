"""Structured JSON Lines logging for harness.

Usage:
    from harness.logger import get_logger

    logger = get_logger()
    logger.info("cli", "command_start", {"command": "run", "args": ["myproject"]})

    with logger.session("ralph-myproject-20260423-103045"):
        logger.info("ralph", "iteration_start", {"iteration": 1})
"""

from __future__ import annotations

import json
import os
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Generator


CST8 = timezone(timedelta(hours=8))

_LOG_LEVELS = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}


def _now() -> str:
    """ISO-8601 timestamp with +08:00 offset."""
    return datetime.now(CST8).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _level_value(level: str) -> int:
    return _LOG_LEVELS.get(level.upper(), 20)


def _should_log(level: str) -> bool:
    env = os.environ.get("HARNESS_LOG_LEVEL", "INFO").upper()
    if env == "DISABLE":
        return False
    return _level_value(level) >= _level_value(env)


def _log_dir(runtime_dir: Path | None = None) -> Path:
    """Resolve log directory from runtime_dir or env."""
    if runtime_dir is not None:
        return runtime_dir / "logs"
    env = os.environ.get("RALPH_RUNTIME_DIR")
    if env:
        return Path(env) / "logs"
    # Fallback: try workspace/.ralph/projects/<cwd_name>/logs
    cwd = Path.cwd()
    for _ in range(4):
        ralph = cwd / ".ralph"
        if ralph.is_dir() and (ralph / "ralph-state.sh").is_file():
            return ralph / "projects" / Path.cwd().name / "logs"
        cwd = cwd.parent
    # Last resort
    return Path.cwd() / ".ralph" / "logs"


def _daily_log_path(log_dir: Path) -> Path:
    today = datetime.now(CST8).strftime("%Y-%m-%d")
    return log_dir / f"harness-{today}.jsonl"


class HarnessLogger:
    """Thread-safe structured JSON Lines logger.

    Writes to ``.ralph/logs/harness-YYYY-MM-DD.jsonl``.
    """

    _instance: HarnessLogger | None = None
    _lock = threading.Lock()

    def __new__(cls, *args: Any, **kwargs: Any) -> HarnessLogger:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, runtime_dir: Path | None = None) -> None:
        if self._initialized:
            return
        self._initialized = True
        self._log_dir = _log_dir(runtime_dir)
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._file_lock = threading.Lock()
        self._session_id: str = ""
        self._file: Path | None = None
        self._fd: Any = None

    def _ensure_file(self) -> Path:
        target = _daily_log_path(self._log_dir)
        if self._file != target:
            if self._fd is not None:
                try:
                    self._fd.close()
                except Exception:
                    pass
            target.parent.mkdir(parents=True, exist_ok=True)
            self._fd = open(target, "a", encoding="utf-8", buffering=1)
            self._file = target
        return target

    def _write(self, record: dict[str, Any]) -> None:
        if os.environ.get("HARNESS_LOG_DISABLE") == "1":
            return
        with self._file_lock:
            self._ensure_file()
            if self._fd is not None:
                self._fd.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                self._fd.flush()

    def _log(
        self,
        level: str,
        scope: str,
        event: str,
        data: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
    ) -> None:
        if not _should_log(level):
            return
        record: dict[str, Any] = {
            "ts": _now(),
            "level": level.upper(),
            "scope": scope,
            "event": event,
        }
        sid = session_id or self._session_id
        if sid:
            record["session_id"] = sid
        if data:
            record["data"] = data
        self._write(record)

    def debug(
        self, scope: str, event: str, data: dict[str, Any] | None = None,
        *, session_id: str | None = None,
    ) -> None:
        self._log("DEBUG", scope, event, data, session_id=session_id)

    def info(
        self, scope: str, event: str, data: dict[str, Any] | None = None,
        *, session_id: str | None = None,
    ) -> None:
        self._log("INFO", scope, event, data, session_id=session_id)

    def warn(
        self, scope: str, event: str, data: dict[str, Any] | None = None,
        *, session_id: str | None = None,
    ) -> None:
        self._log("WARN", scope, event, data, session_id=session_id)

    def error(
        self, scope: str, event: str, data: dict[str, Any] | None = None,
        *, session_id: str | None = None,
    ) -> None:
        self._log("ERROR", scope, event, data, session_id=session_id)

    def critical(
        self, scope: str, event: str, data: dict[str, Any] | None = None,
        *, session_id: str | None = None,
    ) -> None:
        self._log("CRITICAL", scope, event, data, session_id=session_id)

    @contextmanager
    def session(self, session_id: str) -> Generator[None, None, None]:
        """Set session_id for all logs within context."""
        old = self._session_id
        self._session_id = session_id
        try:
            yield
        finally:
            self._session_id = old

    def get_log_dir(self) -> Path:
        return self._log_dir

    def get_session_id(self) -> str:
        return self._session_id


def get_logger(runtime_dir: Path | None = None) -> HarnessLogger:
    """Get the singleton logger instance."""
    return HarnessLogger(runtime_dir)


# ---------------------------------------------------------------------------
# Subprocess output capture (tee to terminal + log file)
# ---------------------------------------------------------------------------


class TeeStream:
    """Captures writes to a stream and duplicates to a log file."""

    def __init__(
        self,
        original: Any,
        log_file: Path,
        prefix: str = "",
    ) -> None:
        self.original = original
        self.log_file = log_file
        self.prefix = prefix
        self._lock = threading.Lock()
        self._fd: Any = None

    def _ensure_fd(self) -> Any:
        if self._fd is None:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            self._fd = open(self.log_file, "a", encoding="utf-8", buffering=1)
        return self._fd

    def write(self, data: str) -> int:
        with self._lock:
            if self._fd is None:
                self._ensure_fd()
            if self._fd is not None:
                self._fd.write(data)
                self._fd.flush()
        return self.original.write(data)

    def flush(self) -> None:
        with self._lock:
            if self._fd is not None:
                self._fd.flush()
        self.original.flush()

    def close(self) -> None:
        with self._lock:
            if self._fd is not None:
                self._fd.close()
                self._fd = None

    def fileno(self) -> int:
        return self.original.fileno()

    def isatty(self) -> bool:
        return self.original.isatty()


@contextmanager
def capture_stdout_stderr(
    log_file: Path,
    *,
    capture: bool = True,
) -> Generator[None, None, None]:
    """Context manager that tees stdout/stderr to a log file.

    If capture is False, yields immediately without redirection.
    """
    if not capture or os.environ.get("HARNESS_LOG_DISABLE") == "1":
        yield
        return

    old_stdout = sys.stdout
    old_stderr = sys.stderr
    tee_out = TeeStream(old_stdout, log_file, prefix="[stdout]")
    tee_err = TeeStream(old_stderr, log_file, prefix="[stderr]")
    sys.stdout = tee_out  # type: ignore[assignment]
    sys.stderr = tee_err  # type: ignore[assignment]
    try:
        yield
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        tee_out.close()
        tee_err.close()


# ---------------------------------------------------------------------------
# Log querying
# ---------------------------------------------------------------------------


def iter_log_files(log_dir: Path) -> Generator[Path, None, None]:
    """Yield log files sorted by date (newest first)."""
    if not log_dir.exists():
        return
    files = sorted(
        (p for p in log_dir.iterdir() if p.is_file() and p.suffix == ".jsonl"),
        key=lambda p: p.name,
        reverse=True,
    )
    yield from files


def iter_log_records(
    log_dir: Path,
    *,
    level: str | None = None,
    scope: str | None = None,
    event: str | None = None,
    session_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 0,
) -> Generator[dict[str, Any], None, None]:
    """Yield log records matching filters."""
    count = 0
    level_val = _level_value(level) if level else 0

    for log_file in iter_log_files(log_dir):
        try:
            with log_file.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if level and _level_value(record.get("level", "INFO")) < level_val:
                        continue
                    if scope and record.get("scope") != scope:
                        continue
                    if event and record.get("event") != event:
                        continue
                    if session_id and record.get("session_id") != session_id:
                        continue
                    if since and record.get("ts", "") < since:
                        continue
                    if until and record.get("ts", "") > until:
                        continue

                    yield record
                    count += 1
                    if limit and count >= limit:
                        return
        except Exception:
            continue


def format_record(record: dict[str, Any]) -> str:
    """Format a log record for human reading."""
    ts = record.get("ts", "")
    level = record.get("level", "INFO")
    scope = record.get("scope", "")
    event = record.get("event", "")
    session = record.get("session_id", "")
    data = record.get("data", {})

    parts = [ts]
    if session:
        parts.append(f"[{session}]")
    parts.append(f"[{level}]")
    parts.append(f"[{scope}]")
    parts.append(event)
    if data:
        data_str = json.dumps(data, ensure_ascii=False, default=str)
        parts.append(data_str)

    return " ".join(parts)
