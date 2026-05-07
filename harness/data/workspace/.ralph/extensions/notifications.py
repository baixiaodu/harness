"""Notification plugin — send webhook alerts on key session events.

Activates only when ``NOTIFY_WEBHOOK_URL`` is set in the environment.
Uses stdlib ``urllib`` only — zero external dependencies.

Configured via environment variables:

- ``NOTIFY_WEBHOOK_URL`` (required): HTTP(S) endpoint to POST to.
- ``NOTIFY_EVENTS`` (optional): Comma-separated event filter.
  Defaults to ``story_complete,story_failed,session_end``.
  Set to ``all`` to receive every event.
"""
from __future__ import annotations

import json
import os
import urllib.request
import urllib.error
from datetime import datetime, timezone

from lib.plugin_api import EventName, HookCallback, IterationContext, PluginAPI

_DEFAULT_EVENTS: set[str] = {"story_complete", "story_failed", "session_end"}


def _active_events() -> set[str]:
    raw = os.environ.get("NOTIFY_EVENTS", "").strip()
    if not raw:
        return _DEFAULT_EVENTS
    if raw.lower() == "all":
        return {
            "session_start", "before_iteration", "after_iteration",
            "story_complete", "story_failed", "session_end",
        }
    return {e.strip() for e in raw.split(",") if e.strip()}


def _send_notification(url: str, payload: dict) -> bool:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError):
        return False


def _make_callback(event: EventName, url: str, events: set[str]) -> HookCallback:
    def _cb(ctx: IterationContext):
        if event not in events:
            return None
        payload = {
            "event": event,
            "story_id": ctx.story_id,
            "story_title": ctx.story_title,
            "project_dir": str(ctx.project_dir),
            "iteration": ctx.iteration,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        _send_notification(url, payload)
        return None
    return _cb


def register(api: PluginAPI) -> None:
    url = os.environ.get("NOTIFY_WEBHOOK_URL", "").strip()
    if not url:
        return

    events = _active_events()
    for event in ("story_complete", "story_failed", "session_end"):
        if event in events:
            api.on(event, _make_callback(event, url, events))
