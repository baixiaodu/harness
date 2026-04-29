"""Centralized timezone and timestamp utilities for the harness package.

Re-exports from lib.tz when available (Ralph runtime), otherwise
provides standalone implementations.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

CST8 = timezone(timedelta(hours=8))


def now_iso() -> str:
    """ISO-8601 timestamp with +08:00 offset."""
    return datetime.now(CST8).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def now_dt() -> datetime:
    """Current datetime as a timezone-aware CST8 object."""
    return datetime.now(CST8)
