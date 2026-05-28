"""SSE events API route."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime
from typing import Any, Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from harness.dashboard.deps import ProjectContext, require_project
from harness.dashboard.io import read_json

router = APIRouter(tags=["events"])


@router.get("/api/projects/{name}/events")
def events(ctx: ProjectContext = Depends(require_project)) -> StreamingResponse:
    """SSE endpoint for real-time log updates."""
    log_file = ctx.runtime_dir / "logs" / "ralph-*.log"
    logs = sorted(ctx.runtime_dir.glob("logs/ralph-*.log"), key=lambda p: p.stat().st_mtime)
    latest = logs[-1] if logs else None

    def event_generator() -> Iterator[str]:
        last_size = latest.stat().st_size if latest else 0
        last_state_hash: str | None = None
        while True:
            time.sleep(2)
            if not latest or not latest.exists():
                continue
            current_size = latest.stat().st_size
            if current_size > last_size:
                new_text = latest.read_text(encoding="utf-8")[last_size:]
                last_size = current_size
                yield f"data: {json.dumps({'type': 'log', 'content': new_text})}\n\n"
            state_file = ctx.runtime_dir / "state" / "session-state.json"
            if state_file.exists():
                try:
                    content = state_file.read_text(encoding="utf-8")
                    state_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
                except OSError:
                    state_hash = None
                if state_hash and state_hash != last_state_hash:
                    last_state_hash = state_hash
                    state = read_json(state_file, {})
                    session = state.get("session", {})
                    current_story = state.get("currentStory") or {}
                    yield f"data: {json.dumps({'type': 'state_changed', 'status': session.get('status', 'unknown'), 'iteration': session.get('currentIteration', 0), 'current_story_id': current_story.get('id', ''), 'current_story_title': current_story.get('title', ''), 'timestamp': datetime.now().isoformat()})}\n\n"

            for marker_name in [".story-approval", ".commit-approval"]:
                marker = ctx.runtime_dir / "state" / marker_name
                if marker.exists():
                    approval = read_json(marker, {})
                    if approval.get("status") == "pending":
                        yield f"data: {json.dumps({'type': 'approval_required', **approval})}\n\n"
                        break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
