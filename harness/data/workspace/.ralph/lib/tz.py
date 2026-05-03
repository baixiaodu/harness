"""Centralized timezone and timestamp utilities.

All modules should import CST8, now_iso, now_dt from this module
instead of defining their own local copies.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

CST8 = timezone(timedelta(hours=8))


def now_iso() -> str:
    """ISO-8601 timestamp with +08:00 offset (matches Ralph convention)."""
    return datetime.now(CST8).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def now_dt() -> datetime:
    """Current datetime as a timezone-aware CST8 object."""
    return datetime.now(CST8)
