"""Plugin discovery and registration for Ralph.

Mirrors the pi-coding-agent extension model used in
`open-harness/packages/sandbox/package.json`:

    {"pi": {"extensions": ["./extensions"]}}

Python equivalent — three search paths, in order. Later registrations
override earlier ones (project > user > built-in):

    1. built-in:   <ralph_dir>/extensions/
    2. user:       ~/.harness/extensions/
    3. project:    <project_dir>/.harness/plugins/extensions/

Each `*.py` file in those directories must export a top-level
`register(api: PluginAPI) -> None` function. Files starting with `_`
are skipped.

Usage from `cli.py`:

    from lib.plugin_loader import load_plugins
    registry = load_plugins(project_dir, runtime_dir)
    wrapper = registry.wrapper_cmd(ctx)
    registry.fire("session_start", ctx)
"""

from __future__ import annotations

import importlib.util
import sys
import traceback
from pathlib import Path
from typing import Iterable

from .plugin_api import (
    CommandHandler,
    DirectoryProvider,
    EventName,
    HookCallback,
    HookResult,
    IterationContext,
    SandboxPlugin,
)

# ---------------------------------------------------------------------------
# Concrete registry implementing the PluginAPI protocol
# ---------------------------------------------------------------------------


class _NoopSandbox:
    """Fallback sandbox used when no plugin registers one.

    `wrap` is the identity — the command vector is exec'd unchanged, so
    the single-agent waterfall path keeps its current behavior.
    """

    name = "noop"

    def wrap(self, cmd: list[str], ctx: IterationContext) -> list[str]:
        return cmd

    def setup(self, ctx: IterationContext) -> None:
        return None

    def teardown(self, ctx: IterationContext) -> None:
        return None


class PluginRegistry:
    """Concrete `PluginAPI` implementation.

    Plugins call `register_sandbox` / `on` / `register_command` against
    an instance of this class during `register(api)`. Ralph then queries
    it for the active sandbox and fires hooks.
    """

    def __init__(self) -> None:
        self._sandbox: SandboxPlugin = _NoopSandbox()
        self._directory: DirectoryProvider | None = None
        self._hooks: dict[str, list[HookCallback]] = {}
        self._commands: dict[str, CommandHandler] = {}
        self._loaded_plugins: list[str] = []

    # ----- PluginAPI surface -------------------------------------------------

    def register_sandbox(self, plugin: SandboxPlugin) -> None:
        self._sandbox = plugin

    def register_directory(self, provider: DirectoryProvider) -> None:
        self._directory = provider

    def on(self, event: EventName, callback: HookCallback) -> None:
        self._hooks.setdefault(event, []).append(callback)

    def register_command(self, name: str, handler: CommandHandler) -> None:
        self._commands[name] = handler

    def notify(self, message: str, level: str = "info") -> None:
        prefix = {"info": "[plugin]", "warn": "[plugin/WARN]", "error": "[plugin/ERROR]"}.get(
            level, "[plugin]"
        )
        stream = sys.stderr if level in ("warn", "error") else sys.stdout
        print(f"{prefix} {message}", file=stream, flush=True)

    # ----- Ralph-side queries ------------------------------------------------

    @property
    def sandbox(self) -> SandboxPlugin:
        return self._sandbox

    @property
    def directory_provider(self) -> DirectoryProvider | None:
        return self._directory

    def workdir(self, ctx: IterationContext) -> Path | None:
        """Return the resolved working directory from the directory provider.

        Returns None if no provider is registered or the provider declines
        to override the directory.
        """
        if self._directory is None:
            return None
        return self._directory.resolve_dir(ctx)

    @property
    def loaded_plugins(self) -> list[str]:
        return list(self._loaded_plugins)

    def wrapper_cmd(self, ctx: IterationContext) -> list[str]:
        """Return the prefix that should wrap subprocess invocations.

        For the noop sandbox this is `[]` (no wrapping). For
        docker-bridge it is `["oh", "shell", NAME, "--"]`. Callers
        prepend this to argv:

            argv = registry.wrapper_cmd(ctx) + ["claude", ...]
        """
        wrapped = self._sandbox.wrap(["__SENTINEL__"], ctx)
        try:
            idx = wrapped.index("__SENTINEL__")
        except ValueError:
            # Plugin replaced the sentinel — treat the entire vector as the wrapper
            return list(wrapped)
        return list(wrapped[:idx])

    def fire(self, event: EventName, ctx: IterationContext) -> HookResult:
        """Fire all hooks for *event*. Returns merged HookResult.

        - `prompt_suffix` is concatenated across hooks (joined by blank lines)
        - `cancel` becomes True if any hook requests it
        - Exceptions in one hook do not block others
        """
        result: HookResult = {}
        suffixes: list[str] = []
        for cb in self._hooks.get(event, []):
            try:
                out = cb(ctx)
            except Exception:  # noqa: BLE001 — plugin isolation
                self.notify(
                    f"hook {event} failed:\n{traceback.format_exc()}", level="error"
                )
                continue
            if not out:
                continue
            if out.get("cancel"):
                result["cancel"] = True
            if "prompt_suffix" in out and out["prompt_suffix"]:
                suffixes.append(str(out["prompt_suffix"]))
        if suffixes:
            result["prompt_suffix"] = "\n\n".join(suffixes)
        return result

    def run_command(self, name: str, argv: list[str]) -> int:
        handler = self._commands.get(name)
        if handler is None:
            self.notify(f"unknown plugin command: {name}", level="error")
            return 127
        try:
            return int(handler(argv))
        except Exception:  # noqa: BLE001
            self.notify(
                f"command {name} crashed:\n{traceback.format_exc()}", level="error"
            )
            return 1


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def _search_paths(project_dir: Path, runtime_dir: Path) -> list[Path]:
    """Return plugin directories in load order (later wins on conflicts)."""
    candidates = [
        runtime_dir / "extensions",
        Path.home() / ".harness" / "extensions",
        project_dir / ".harness" / "plugins" / "extensions",
    ]
    return [p for p in candidates if p.is_dir()]


def _iter_plugin_files(directory: Path) -> Iterable[Path]:
    """Yield plugin module files (.py or compiled .so/.pyd).

    Modules are keyed by stem (e.g. ``noop`` from ``noop.py`` or
    ``noop.cpython-314-darwin.so``). When both forms exist for the same
    module the compiled form wins, matching the deploy contract used by
    ``harness init`` / ``harness sync``.
    """
    by_stem: dict[str, Path] = {}
    for entry in sorted(directory.iterdir()):
        if not entry.is_file():
            continue
        if entry.name.startswith("_"):
            continue

        # Compiled extension: noop.cpython-314-darwin.so → stem 'noop'
        if entry.suffix in (".so", ".pyd"):
            stem = entry.name.split(".", 1)[0]
            # Skip .so whose ABI tag doesn't match the current interpreter
            py_tag = sys.implementation.cache_tag  # e.g. 'cpython-313'
            if not entry.name.startswith(f"{stem}.{py_tag}"):
                continue
            by_stem[stem] = entry  # compiled overrides any pure .py
            continue

        # Pure Python: noop.py → stem 'noop'
        if entry.suffix == ".py":
            stem = entry.stem
            by_stem.setdefault(stem, entry)

    yield from sorted(by_stem.values())


def _import_module(file_path: Path):
    """Load a plugin file as an isolated module.

    For .py sources, the module is registered in sys.modules under a
    synthetic name keyed on the absolute path so duplicate basenames in
    different directories do not collide.

    For compiled .so/.pyd extensions the spec name's final segment MUST
    match the embedded ``PyInit_<stem>`` symbol — otherwise Python cannot
    locate the init function. Same-stem extensions in different directories
    therefore share a sys.modules slot (later one wins); plugin authors who
    need both should rename one of them.
    """
    abs_path = file_path.resolve()
    if file_path.suffix in (".so", ".pyd"):
        # Filename pattern: noop.cpython-314-darwin.so → stem 'noop'
        mod_name = file_path.name.split(".", 1)[0]
    else:
        mod_name = "ralph_plugin_" + str(abs(hash(str(abs_path))))
    spec = importlib.util.spec_from_file_location(mod_name, abs_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot build import spec for {abs_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

_REGISTRY: PluginRegistry | None = None


def load_plugins(project_dir: Path, runtime_dir: Path) -> PluginRegistry:
    """Build a fresh registry by scanning all plugin directories.

    Replaces any previous module-level singleton — callers should treat
    the returned object as the new authority.
    """
    global _REGISTRY
    registry = PluginRegistry()

    for directory in _search_paths(project_dir, runtime_dir):
        for plugin_file in _iter_plugin_files(directory):
            try:
                module = _import_module(plugin_file)
            except Exception:  # noqa: BLE001
                registry.notify(
                    f"failed to import {plugin_file}:\n{traceback.format_exc()}",
                    level="error",
                )
                continue

            register_fn = getattr(module, "register", None)
            if not callable(register_fn):
                registry.notify(
                    f"{plugin_file} has no top-level register(api) — skipped",
                    level="warn",
                )
                continue

            try:
                register_fn(registry)
            except Exception:  # noqa: BLE001
                registry.notify(
                    f"register() failed in {plugin_file}:\n{traceback.format_exc()}",
                    level="error",
                )
                continue

            registry._loaded_plugins.append(str(plugin_file))

    _REGISTRY = registry
    return registry


def get_registry() -> PluginRegistry:
    """Return the singleton built by the most recent `load_plugins` call.

    Lazily initializes an empty (noop-only) registry if `load_plugins`
    has not been invoked — keeps single-call sites safe.
    """
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = PluginRegistry()
    return _REGISTRY
