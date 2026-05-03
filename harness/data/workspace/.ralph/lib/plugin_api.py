"""Plugin API for Ralph.

Mirrors the pi-coding-agent ExtensionAPI surface used by
`open-harness/packages/sandbox/extensions/sandbox.ts`:

    export default function (pi: ExtensionAPI) {
      pi.registerTool(...)
      pi.registerCommand("name", { handler })
      pi.on("session_start", (event, ctx) => {...})
    }

Python equivalent:

    def register(api: PluginAPI) -> None:
        api.register_sandbox(MyPlugin())
        api.register_command("name", handler)
        api.on("session_start", callback)

A plugin file lives at `extensions/<name>.py` and exports `register`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Protocol, TypedDict, runtime_checkable

EventName = Literal[
    "session_start",
    "before_iteration",
    "after_iteration",
    "story_complete",
    "story_failed",
    "session_end",
]


@dataclass(frozen=True)
class IterationContext:
    """Read-only context handed to every plugin hook and sandbox method."""

    project_dir: Path
    runtime_dir: Path
    story_id: str = ""
    story_title: str = ""
    iteration: int = 0
    timeout_s: int = 0
    is_parallel: bool = False
    worktree_dir: Path | None = None

    def to_json(self) -> dict:
        return {
            "project_dir": str(self.project_dir),
            "runtime_dir": str(self.runtime_dir),
            "story_id": self.story_id,
            "story_title": self.story_title,
            "iteration": self.iteration,
            "timeout_s": self.timeout_s,
            "is_parallel": self.is_parallel,
            "worktree_dir": str(self.worktree_dir) if self.worktree_dir else None,
        }

    @classmethod
    def from_json(cls, data: dict) -> "IterationContext":
        worktree = data.get("worktree_dir")
        return cls(
            project_dir=Path(data.get("project_dir", ".")),
            runtime_dir=Path(data.get("runtime_dir", ".")),
            story_id=data.get("story_id", "") or "",
            story_title=data.get("story_title", "") or "",
            iteration=int(data.get("iteration", 0) or 0),
            timeout_s=int(data.get("timeout_s", 0) or 0),
            is_parallel=bool(data.get("is_parallel", False)),
            worktree_dir=Path(worktree) if worktree else None,
        )


class HookResult(TypedDict, total=False):
    """Optional return value from a hook callback."""

    prompt_suffix: str
    cancel: bool


HookCallback = Callable[[IterationContext], "HookResult | None"]
CommandHandler = Callable[[list[str]], int]


@runtime_checkable
class SandboxPlugin(Protocol):
    """Sandbox plugin contract.

    `wrap` returns the actual command vector to exec — for the noop
    plugin this is `cmd` itself; for docker-bridge this prepends
    `["oh", "shell", NAME, "--"]`.
    """

    name: str

    def wrap(self, cmd: list[str], ctx: IterationContext) -> list[str]: ...

    def setup(self, ctx: IterationContext) -> None: ...

    def teardown(self, ctx: IterationContext) -> None: ...


@runtime_checkable
class DirectoryProvider(Protocol):
    """Directory provider plugin contract.

    Influences the working directory for the iteration.
    Orthogonal to SandboxPlugin: sandbox = execution environment prefix,
    directory = where the command runs. Both compose naturally:

        docker exec -w <workdir> <container> claude ...

    The worktree extension registers here, not as a sandbox.
    """

    name: str

    def resolve_dir(self, ctx: IterationContext) -> Path | None:
        """Return the working directory for this iteration, or None to use default."""
        ...

    def setup(self, ctx: IterationContext) -> None: ...

    def teardown(self, ctx: IterationContext) -> None: ...


class PluginAPI(Protocol):
    """API handed to plugin `register(api)` functions."""

    def register_sandbox(self, plugin: SandboxPlugin) -> None: ...

    def register_directory(self, provider: DirectoryProvider) -> None: ...

    def on(self, event: EventName, callback: HookCallback) -> None: ...

    def register_command(self, name: str, handler: CommandHandler) -> None: ...

    def notify(
        self,
        message: str,
        level: Literal["info", "warn", "error"] = "info",
    ) -> None: ...
