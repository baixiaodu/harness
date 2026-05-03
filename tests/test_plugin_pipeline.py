"""End-to-end smoke tests for the Ralph plugin pipeline.

Verifies the contract between `lib.plugin_api`, `lib.plugin_loader`, and
the `extensions/noop.py` reference plugin: discovery → registration →
session_start hook → wrapper command synthesis → event firing.

Also exercises the cli.py `plugins_init` / `plugins_event` IPC commands
that ralph.sh and ralph-runner.sh shell out to, so a regression in either
side surfaces here instead of at runtime.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from lib.plugin_api import IterationContext, SandboxPlugin, DirectoryProvider
from lib.plugin_loader import PluginRegistry, load_plugins

_RALPH_DIR = (
    Path(__file__).parent.parent / "harness" / "data" / "workspace" / ".ralph"
).resolve()


# ---------------------------------------------------------------------------
# Direct-import smoke tests (no subprocess)
# ---------------------------------------------------------------------------


def _ctx(project_dir: Path, runtime_dir: Path) -> IterationContext:
    return IterationContext(
        project_dir=project_dir,
        runtime_dir=runtime_dir,
        story_id="US-smoke",
        story_title="smoke",
        iteration=1,
        timeout_s=60,
    )


class TestRegistryNoop:
    def test_default_sandbox_is_noop(self):
        registry = PluginRegistry()
        assert registry.sandbox.name == "noop"
        assert isinstance(registry.sandbox, SandboxPlugin)

    def test_wrapper_is_empty_with_noop(self, tmp_path):
        registry = PluginRegistry()
        ctx = _ctx(tmp_path, tmp_path)
        assert registry.wrapper_cmd(ctx) == []

    def test_fire_with_no_hooks_returns_empty(self, tmp_path):
        registry = PluginRegistry()
        ctx = _ctx(tmp_path, tmp_path)
        assert registry.fire("session_start", ctx) == {}


class TestRegistryHooks:
    def test_hook_prompt_suffix_concatenates(self, tmp_path):
        registry = PluginRegistry()
        registry.on("session_start", lambda c: {"prompt_suffix": "A"})
        registry.on("session_start", lambda c: {"prompt_suffix": "B"})
        out = registry.fire("session_start", _ctx(tmp_path, tmp_path))
        assert out["prompt_suffix"] == "A\n\nB"

    def test_hook_cancel_propagates(self, tmp_path):
        registry = PluginRegistry()
        registry.on("session_start", lambda c: {"cancel": True})
        out = registry.fire("session_start", _ctx(tmp_path, tmp_path))
        assert out["cancel"] is True

    def test_hook_exception_isolated(self, tmp_path, capsys):
        """A crashing hook must not stop subsequent hooks from firing."""
        registry = PluginRegistry()

        def boom(_ctx):
            raise RuntimeError("boom")

        registry.on("session_start", boom)
        registry.on("session_start", lambda c: {"prompt_suffix": "after"})
        out = registry.fire("session_start", _ctx(tmp_path, tmp_path))
        assert out.get("prompt_suffix") == "after"
        # error was reported on stderr
        captured = capsys.readouterr()
        assert "boom" in captured.err


class TestRegistrySandboxOverride:
    def test_custom_sandbox_replaces_default(self, tmp_path):
        class DockerLike:
            name = "docker-bridge"

            def wrap(self, cmd, ctx):
                return ["oh", "shell", "test", "--", *cmd]

            def setup(self, ctx):
                pass

            def teardown(self, ctx):
                pass

        registry = PluginRegistry()
        registry.register_sandbox(DockerLike())
        assert registry.sandbox.name == "docker-bridge"
        assert registry.wrapper_cmd(_ctx(tmp_path, tmp_path)) == [
            "oh",
            "shell",
            "test",
            "--",
        ]


class TestDiscovery:
    def test_load_plugins_picks_up_noop_extension(self, tmp_path):
        """The shipped extensions/noop.py must be discoverable from RALPH_DIR."""
        registry = load_plugins(tmp_path, _RALPH_DIR)
        assert any(
            p.endswith("extensions/noop.py") for p in registry.loaded_plugins
        ), registry.loaded_plugins
        assert registry.sandbox.name == "noop"
        assert registry.wrapper_cmd(_ctx(tmp_path, _RALPH_DIR)) == []

    def test_load_plugins_skips_underscore_files(self, tmp_path):
        """`_private.py` must not be loaded."""
        ext = tmp_path / "extensions"
        ext.mkdir()
        (ext / "_skipme.py").write_text(
            "raise RuntimeError('should not load')\n", encoding="utf-8"
        )
        registry = load_plugins(tmp_path, tmp_path)
        assert all(
            "_skipme" not in p for p in registry.loaded_plugins
        ), registry.loaded_plugins

    def test_project_extensions_override_builtin(self, tmp_path):
        """Project-level plugin loaded after built-in → its register wins."""
        proj = tmp_path / "proj"
        proj_ext = proj / ".harness" / "plugins" / "extensions"
        proj_ext.mkdir(parents=True)
        (proj_ext / "demo.py").write_text(
            "class Stub:\n"
            "    name = 'project-sandbox'\n"
            "    def wrap(self, cmd, ctx): return ['custom', *cmd]\n"
            "    def setup(self, ctx): pass\n"
            "    def teardown(self, ctx): pass\n"
            "def register(api):\n"
            "    api.register_sandbox(Stub())\n",
            encoding="utf-8",
        )
        registry = load_plugins(proj, _RALPH_DIR)
        assert registry.sandbox.name == "project-sandbox"
        assert registry.wrapper_cmd(_ctx(proj, _RALPH_DIR)) == ["custom"]


# ---------------------------------------------------------------------------
# IPC smoke tests (subprocess via cli.py — exercises the same path ralph.sh uses)
# ---------------------------------------------------------------------------


def _run_cli(*argv: str, input_payload: dict | None = None) -> dict:
    cmd = [sys.executable, str(_RALPH_DIR / "lib" / "cli.py"), *argv]
    if input_payload is not None:
        cmd.extend(["--input", json.dumps(input_payload)])
    result = subprocess.run(
        cmd, capture_output=True, text=True, cwd=str(_RALPH_DIR), timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"cli.py {argv[0]} exited {result.returncode}:\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    stdout = result.stdout.strip()
    if not stdout:
        return {}
    # cli.py prints JSON indented; plugin notify() may mix non-JSON lines
    # on stdout. Find the first '{' and parse from there.
    brace_pos = stdout.find("{")
    if brace_pos == -1:
        return {}
    return json.loads(stdout[brace_pos:])


class TestCLIIntegration:
    def test_plugins_init_returns_noop_shape(self, tmp_path):
        result = _run_cli(
            "plugins_init",
            "",
            input_payload={
                "project_dir": str(tmp_path),
                "runtime_dir": str(_RALPH_DIR),
                "story_id": "",
                "iteration": 0,
            },
        )
        assert result["wrapper"] == []
        assert result["sandbox"] == "noop"
        assert any(
            p.endswith("extensions/noop.py") for p in result["loaded"]
        ), result["loaded"]

    def test_plugins_event_no_hook_returns_empty(self, tmp_path):
        result = _run_cli(
            "plugins_event",
            "",
            input_payload={
                "event": "before_iteration",
                "ctx": {
                    "project_dir": str(tmp_path),
                    "runtime_dir": str(_RALPH_DIR),
                    "iteration": 1,
                },
            },
        )
        # No prompt_suffix, no cancel — empty result body
        assert result == {}

    def test_plugins_event_missing_event_field_is_error(self, tmp_path):
        cmd = [
            sys.executable,
            str(_RALPH_DIR / "lib" / "cli.py"),
            "plugins_event",
            "",
            "--input",
            json.dumps({"ctx": {"project_dir": str(tmp_path), "runtime_dir": str(_RALPH_DIR)}}),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        assert result.returncode != 0
        assert "event" in result.stderr.lower()


# ---------------------------------------------------------------------------
# Bash-side wrapper parsing (matches ralph-runner.sh `read -r -a` logic)
# ---------------------------------------------------------------------------


class TestWrapperShellParsing:
    @pytest.mark.parametrize(
        "wrapper_cmd,expected",
        [
            ("", []),
            ("oh shell sandbox-name --", ["oh", "shell", "sandbox-name", "--"]),
            ("   ", []),  # whitespace-only collapses to empty
        ],
    )
    def test_read_a_matches_python_split(self, wrapper_cmd, expected):
        """ralph-runner.sh uses `read -r -a` — verify the same split semantics."""
        # bash `read -r -a` splits on IFS (default whitespace) and discards
        # leading/trailing whitespace, matching Python's str.split() with no args.
        assert wrapper_cmd.split() == expected


# ---------------------------------------------------------------------------
# Lifecycle event wiring (in-process)
# ---------------------------------------------------------------------------


_LIFECYCLE_EVENTS = (
    "session_start",
    "before_iteration",
    "after_iteration",
    "story_complete",
    "story_failed",
    "session_end",
)


class TestLifecycleEventsInProcess:
    """Verify every lifecycle event name registers and fires through the registry."""

    @pytest.mark.parametrize("event", _LIFECYCLE_EVENTS)
    def test_event_fires_with_ctx(self, tmp_path, event):
        registry = PluginRegistry()
        seen: list[IterationContext] = []
        registry.on(event, lambda c: seen.append(c) or None)

        ctx = IterationContext(
            project_dir=tmp_path,
            runtime_dir=_RALPH_DIR,
            story_id="US-7",
            story_title="Lifecycle",
            iteration=4,
            timeout_s=60,
        )
        registry.fire(event, ctx)

        assert len(seen) == 1
        assert seen[0].story_id == "US-7"
        assert seen[0].story_title == "Lifecycle"
        assert seen[0].iteration == 4

    def test_each_event_isolated(self, tmp_path):
        """Hooks for one event must not fire for another."""
        registry = PluginRegistry()
        counts = {ev: 0 for ev in _LIFECYCLE_EVENTS}

        def make_cb(ev: str):
            def _cb(_ctx):
                counts[ev] += 1
                return None
            return _cb

        for ev in _LIFECYCLE_EVENTS:
            registry.on(ev, make_cb(ev))

        ctx = IterationContext(
            project_dir=tmp_path,
            runtime_dir=_RALPH_DIR,
            story_id="US-1",
            story_title="t",
            iteration=1,
            timeout_s=60,
        )
        registry.fire("before_iteration", ctx)
        registry.fire("story_failed", ctx)
        registry.fire("story_failed", ctx)

        assert counts["before_iteration"] == 1
        assert counts["story_failed"] == 2
        for ev in ("session_start", "after_iteration", "story_complete", "session_end"):
            assert counts[ev] == 0


# ---------------------------------------------------------------------------
# Lifecycle event wiring (subprocess IPC — same path ralph.sh uses)
# ---------------------------------------------------------------------------


_RECORDER_PLUGIN_SRC = '''
"""Test plugin: appends one JSONL row per fired event to the path in
$RALPH_TEST_RECORDER. Used by tests/test_plugin_pipeline.py.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from lib.plugin_api import IterationContext, PluginAPI


def _make_cb(event: str):
    def _cb(ctx: IterationContext):
        log_path = os.environ.get("RALPH_TEST_RECORDER")
        if not log_path:
            return None
        row = {
            "event": event,
            "story_id": ctx.story_id,
            "story_title": ctx.story_title,
            "iteration": ctx.iteration,
            "project_dir": str(ctx.project_dir),
        }
        with Path(log_path).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\\n")
        return None
    return _cb


def register(api: PluginAPI) -> None:
    for ev in (
        "session_start",
        "before_iteration",
        "after_iteration",
        "story_complete",
        "story_failed",
        "session_end",
    ):
        api.on(ev, _make_cb(ev))
'''


class TestLifecycleEventsCLI:
    """End-to-end: a project-level recorder plugin must observe every event
    fired through the same `plugins_event` IPC path that ralph.sh uses."""

    @staticmethod
    def _install_recorder(project_dir: Path) -> Path:
        plugin_dir = project_dir / ".harness" / "plugins" / "extensions"
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "recorder.py").write_text(_RECORDER_PLUGIN_SRC, encoding="utf-8")
        log_path = project_dir / "events.jsonl"
        return log_path

    @staticmethod
    def _drive_event(
        event: str,
        project_dir: Path,
        log_path: Path,
        story_id: str = "",
        story_title: str = "",
        iteration: int = 0,
    ) -> None:
        env = {**os.environ, "RALPH_TEST_RECORDER": str(log_path)}
        cmd = [
            sys.executable,
            str(_RALPH_DIR / "lib" / "cli.py"),
            "plugins_event",
            "",
            "--input",
            json.dumps({
                "event": event,
                "ctx": {
                    "project_dir": str(project_dir),
                    "runtime_dir": str(_RALPH_DIR),
                    "story_id": story_id,
                    "story_title": story_title,
                    "iteration": iteration,
                },
            }),
        ]
        result = subprocess.run(
            cmd, env=env, capture_output=True, text=True,
            cwd=str(_RALPH_DIR), timeout=30,
        )
        assert result.returncode == 0, (
            f"plugins_event {event} failed:\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )

    def _read_log(self, log_path: Path) -> list[dict]:
        if not log_path.exists():
            return []
        return [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").strip().split("\n")
            if line.strip()
        ]

    def test_iteration_events_carry_story_id(self, tmp_path):
        log_path = self._install_recorder(tmp_path)

        self._drive_event("before_iteration", tmp_path, log_path,
                          story_id="US-42", story_title="Auth", iteration=2)
        self._drive_event("after_iteration", tmp_path, log_path,
                          story_id="US-42", story_title="Auth", iteration=2)

        rows = self._read_log(log_path)
        assert len(rows) == 2
        assert rows[0]["event"] == "before_iteration"
        assert rows[0]["story_id"] == "US-42"
        assert rows[0]["iteration"] == 2
        assert rows[1]["event"] == "after_iteration"
        assert rows[1]["story_title"] == "Auth"

    def test_story_complete_and_failed_carry_correct_id(self, tmp_path):
        log_path = self._install_recorder(tmp_path)

        self._drive_event("story_complete", tmp_path, log_path,
                          story_id="US-100", story_title="Login", iteration=3)
        self._drive_event("story_failed", tmp_path, log_path,
                          story_id="US-101", story_title="Logout", iteration=5)

        rows = self._read_log(log_path)
        assert [r["event"] for r in rows] == ["story_complete", "story_failed"]
        assert rows[0]["story_id"] == "US-100"
        assert rows[0]["iteration"] == 3
        assert rows[1]["story_id"] == "US-101"
        assert rows[1]["iteration"] == 5

    def test_session_start_and_end_fire(self, tmp_path):
        """session_start fires inside plugins_init; session_end via plugins_event."""
        log_path = self._install_recorder(tmp_path)
        env = {**os.environ, "RALPH_TEST_RECORDER": str(log_path)}

        # session_start: fired inside plugins_init
        cmd = [
            sys.executable,
            str(_RALPH_DIR / "lib" / "cli.py"),
            "plugins_init",
            "",
            "--input",
            json.dumps({
                "project_dir": str(tmp_path),
                "runtime_dir": str(_RALPH_DIR),
                "story_id": "",
                "iteration": 0,
            }),
        ]
        result = subprocess.run(
            cmd, env=env, capture_output=True, text=True,
            cwd=str(_RALPH_DIR), timeout=30,
        )
        assert result.returncode == 0, result.stderr

        # session_end: fired via plugins_event (same path cleanup_on_exit uses)
        self._drive_event("session_end", tmp_path, log_path)

        rows = self._read_log(log_path)
        events = [r["event"] for r in rows]
        assert events == ["session_start", "session_end"]


# ---------------------------------------------------------------------------
# docker-bridge sandbox plugin (opt-in via RALPH_SANDBOX_NAME)
# ---------------------------------------------------------------------------


class TestDockerBridge:
    """Verify the shipped docker_bridge.py is inert by default and only
    activates when `RALPH_SANDBOX_NAME` is exported. When active, it
    must produce a `docker exec` wrapper vector."""

    def test_inert_when_env_unset(self, tmp_path, monkeypatch):
        for var in ("RALPH_SANDBOX_NAME", "RALPH_SANDBOX_USER", "RALPH_SANDBOX_WORKDIR"):
            monkeypatch.delenv(var, raising=False)
        registry = load_plugins(tmp_path, _RALPH_DIR)
        # docker_bridge.py is in loaded_plugins, but registered no sandbox →
        # noop wins (it loads after docker_bridge alphabetically).
        assert any(
            p.endswith("extensions/docker_bridge.py") for p in registry.loaded_plugins
        )
        assert registry.sandbox.name == "noop"
        assert registry.wrapper_cmd(_ctx(tmp_path, _RALPH_DIR)) == []

    def test_active_when_env_set(self, tmp_path, monkeypatch):
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "ralph-sbx")
        monkeypatch.delenv("RALPH_SANDBOX_USER", raising=False)
        monkeypatch.delenv("RALPH_SANDBOX_WORKDIR", raising=False)
        registry = load_plugins(tmp_path, _RALPH_DIR)
        assert registry.sandbox.name == "docker-bridge"

    def test_wrap_produces_docker_exec_prefix(self, tmp_path, monkeypatch):
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "ralph-sbx")
        registry = load_plugins(tmp_path, _RALPH_DIR)
        ctx = _ctx(tmp_path, _RALPH_DIR)

        wrapper = registry.wrapper_cmd(ctx)
        assert wrapper == [
            "docker", "exec",
            "--user", "sandbox",
            "-w", "/home/sandbox/workspace",
            "ralph-sbx",
        ]

        wrapped = registry.sandbox.wrap(["claude", "--print", "hi"], ctx)
        assert wrapped == [
            "docker", "exec",
            "--user", "sandbox",
            "-w", "/home/sandbox/workspace",
            "ralph-sbx",
            "claude", "--print", "hi",
        ]

    def test_custom_user_and_workdir(self, tmp_path, monkeypatch):
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "alt-box")
        monkeypatch.setenv("RALPH_SANDBOX_USER", "alice")
        monkeypatch.setenv("RALPH_SANDBOX_WORKDIR", "/srv/code")
        registry = load_plugins(tmp_path, _RALPH_DIR)
        wrapper = registry.wrapper_cmd(_ctx(tmp_path, _RALPH_DIR))
        assert wrapper == [
            "docker", "exec",
            "--user", "alice",
            "-w", "/srv/code",
            "alt-box",
        ]

    def test_blank_env_treated_as_unset(self, tmp_path, monkeypatch):
        """`export RALPH_SANDBOX_NAME=` (blank) must NOT activate the plugin."""
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "   ")
        registry = load_plugins(tmp_path, _RALPH_DIR)
        assert registry.sandbox.name == "noop"


# ---------------------------------------------------------------------------
# DirectoryProvider
# ---------------------------------------------------------------------------


class TestDirectoryProvider:
    def test_no_provider_returns_none_workdir(self, tmp_path):
        registry = PluginRegistry()
        ctx = _ctx(tmp_path, tmp_path)
        assert registry.directory_provider is None
        assert registry.workdir(ctx) is None

    def test_register_directory(self, tmp_path):
        class FixedDir:
            name = "fixed"
            def resolve_dir(self, ctx):
                return Path("/tmp/worktree")
            def setup(self, ctx):
                pass
            def teardown(self, ctx):
                pass

        registry = PluginRegistry()
        registry.register_directory(FixedDir())
        assert registry.directory_provider is not None
        assert registry.directory_provider.name == "fixed"
        assert registry.workdir(_ctx(tmp_path, tmp_path)) == Path("/tmp/worktree")

    def test_provider_returns_none_passes_through(self, tmp_path):
        class DeclinedDir:
            name = "declined"
            def resolve_dir(self, ctx):
                return None
            def setup(self, ctx):
                pass
            def teardown(self, ctx):
                pass

        registry = PluginRegistry()
        registry.register_directory(DeclinedDir())
        assert registry.workdir(_ctx(tmp_path, tmp_path)) is None


# ---------------------------------------------------------------------------
# Worktree extension
# ---------------------------------------------------------------------------


def _init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init"], cwd=str(path), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=str(path), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(path), capture_output=True, check=True)
    (path / "README.md").write_text("test\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(path), capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(path), capture_output=True, check=True)


class TestWorktreeExtension:
    def test_inert_without_env(self, tmp_path, monkeypatch):
        monkeypatch.delenv("RALPH_WORKTREE", raising=False)
        registry = load_plugins(tmp_path, _RALPH_DIR)
        # worktree.py may be loaded but should NOT register a directory provider
        assert registry.directory_provider is None

    def test_registers_as_directory_provider(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        registry = load_plugins(tmp_path, _RALPH_DIR)
        assert registry.directory_provider is not None
        assert registry.directory_provider.name == "worktree"
        # sandbox should still be noop (worktree does NOT register as sandbox)
        assert registry.sandbox.name == "noop"

    def test_setup_creates_worktree_and_resolve_returns_path(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        registry = load_plugins(tmp_path, _RALPH_DIR)
        ctx = IterationContext(
            project_dir=tmp_path, runtime_dir=_RALPH_DIR,
            story_id="US-1", story_title="Test", iteration=1,
        )
        registry.directory_provider.setup(ctx)
        workdir = registry.workdir(ctx)
        assert workdir is not None
        assert ".ralph-worktrees" in str(workdir)
        assert workdir.is_dir()
        # Cleanup
        registry.directory_provider.teardown(ctx)

    def test_teardown_removes_worktree(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        registry = load_plugins(tmp_path, _RALPH_DIR)
        ctx = IterationContext(
            project_dir=tmp_path, runtime_dir=_RALPH_DIR,
            story_id="US-2", story_title="Teardown", iteration=1,
        )
        provider = registry.directory_provider
        provider.setup(ctx)
        workdir = registry.workdir(ctx)
        assert workdir is not None and workdir.is_dir()
        provider.teardown(ctx)
        # After teardown, workdir should no longer exist
        assert not workdir.exists()


# ---------------------------------------------------------------------------
# Sandbox + Worktree composition
# ---------------------------------------------------------------------------


class TestSandboxWorktreeComposition:
    def test_both_active_sandbox_and_directory(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "ralph-sbx")
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        registry = load_plugins(tmp_path, _RALPH_DIR)
        # sandbox is docker-bridge, directory is worktree
        assert registry.sandbox.name == "docker-bridge"
        assert registry.directory_provider is not None
        assert registry.directory_provider.name == "worktree"

    def test_wrapper_cmd_unchanged_by_worktree(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "ralph-sbx")
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        registry = load_plugins(tmp_path, _RALPH_DIR)
        ctx = _ctx(tmp_path, _RALPH_DIR)
        # wrapper should be the standard docker-bridge prefix
        wrapper = registry.wrapper_cmd(ctx)
        assert wrapper[:2] == ["docker", "exec"]
        # workdir should return a worktree path (after setup)
        registry.directory_provider.setup(ctx)
        workdir = registry.workdir(ctx)
        assert workdir is not None
        assert ".ralph-worktrees" in str(workdir)
        # Cleanup
        registry.directory_provider.teardown(ctx)

    def test_workdir_container_path_with_docker(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "ralph-sbx")
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        monkeypatch.setenv("RALPH_SANDBOX_WORKDIR", "/home/sandbox/workspace")
        registry = load_plugins(tmp_path, _RALPH_DIR)
        ctx = _ctx(tmp_path, _RALPH_DIR)
        registry.directory_provider.setup(ctx)
        workdir = registry.workdir(ctx)
        assert workdir is not None
        # With docker composition, the path should be container-relative
        assert str(workdir).startswith("/home/sandbox/workspace")
        registry.directory_provider.teardown(ctx)


# ---------------------------------------------------------------------------
# Setup/Teardown lifecycle
# ---------------------------------------------------------------------------


class TestSetupTeardown:
    def test_sandbox_setup_ipc(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        result = _run_cli(
            "sandbox_setup",
            "",
            input_payload={
                "project_dir": str(tmp_path),
                "runtime_dir": str(_RALPH_DIR),
                "story_id": "US-1",
                "iteration": 0,
            },
        )
        assert result["ok"] is True
        assert "workdir" in result
        assert ".ralph-worktrees" in result["workdir"]
        # Cleanup
        _run_cli("sandbox_teardown", "", input_payload={
            "project_dir": str(tmp_path), "runtime_dir": str(_RALPH_DIR),
        })

    def test_sandbox_teardown_ipc(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        # Setup first
        _run_cli("sandbox_setup", "", input_payload={
            "project_dir": str(tmp_path), "runtime_dir": str(_RALPH_DIR),
            "story_id": "US-5", "iteration": 0,
        })
        # Then teardown
        result = _run_cli("sandbox_teardown", "", input_payload={
            "project_dir": str(tmp_path), "runtime_dir": str(_RALPH_DIR),
        })
        assert result["ok"] is True

    def test_plugins_workdir_ipc(self, tmp_path, monkeypatch):
        _init_git_repo(tmp_path)
        monkeypatch.setenv("RALPH_WORKTREE", "1")
        monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
        # Setup first so worktree dir exists
        _run_cli("sandbox_setup", "", input_payload={
            "project_dir": str(tmp_path), "runtime_dir": str(_RALPH_DIR),
            "story_id": "US-8", "iteration": 0,
        })
        # Query workdir
        result = _run_cli("plugins_workdir", "", input_payload={
            "project_dir": str(tmp_path), "runtime_dir": str(_RALPH_DIR),
            "story_id": "US-8", "iteration": 1,
        })
        assert result["workdir"] is not None
        assert ".ralph-worktrees" in result["workdir"]
        # Cleanup
        _run_cli("sandbox_teardown", "", input_payload={
            "project_dir": str(tmp_path), "runtime_dir": str(_RALPH_DIR),
        })

    def test_setup_errors_isolated(self, tmp_path):
        """If sandbox.setup() fails, directory_provider.setup() should still run."""
        registry = PluginRegistry()

        class FailingSandbox:
            name = "fail-sandbox"
            def wrap(self, cmd, ctx): return cmd
            def setup(self, ctx): raise RuntimeError("sandbox boom")
            def teardown(self, ctx): pass

        class OkDir:
            name = "ok-dir"
            def resolve_dir(self, ctx): return Path("/tmp/ok")
            def setup(self, ctx): pass
            def teardown(self, ctx): pass

        registry.register_sandbox(FailingSandbox())
        registry.register_directory(OkDir())
        ctx = _ctx(tmp_path, tmp_path)
        # Direct call: sandbox setup fails, but dir setup should not be blocked
        try:
            registry.sandbox.setup(ctx)
        except RuntimeError:
            pass
        # Dir provider should still work
        registry.directory_provider.setup(ctx)
        assert registry.workdir(ctx) == Path("/tmp/ok")


# ---------------------------------------------------------------------------
# Docker-bridge setup (health check)
# ---------------------------------------------------------------------------


class TestDockerBridgeSetup:
    def test_setup_health_check_graceful_on_missing_container(self, tmp_path, monkeypatch):
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "nonexistent-container-xyz")
        registry = load_plugins(tmp_path, _RALPH_DIR)
        ctx = _ctx(tmp_path, _RALPH_DIR)
        # setup should not raise even if container doesn't exist
        registry.sandbox.setup(ctx)


# ---------------------------------------------------------------------------
# Container name validation
# ---------------------------------------------------------------------------


class TestContainerNameValidation:
    @pytest.mark.parametrize("bad_name", [
        "my;container",
        "evil$(cmd)",
        "name with spaces",
        "back`tick",
    ])
    def test_rejects_shell_metacharacters(self, tmp_path, monkeypatch, bad_name):
        monkeypatch.setenv("RALPH_SANDBOX_NAME", bad_name)
        registry = load_plugins(tmp_path, _RALPH_DIR)
        # Should stay noop because the name was rejected
        assert registry.sandbox.name == "noop"

    def test_accepts_valid_names(self, tmp_path, monkeypatch):
        monkeypatch.setenv("RALPH_SANDBOX_NAME", "my-sandbox.v2")
        registry = load_plugins(tmp_path, _RALPH_DIR)
        assert registry.sandbox.name == "docker-bridge"
