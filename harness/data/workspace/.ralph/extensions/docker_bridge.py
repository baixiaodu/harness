"""Docker-bridge sandbox plugin: runs each iteration's command inside a
named docker container via `docker exec`.

Reference: `open-harness/packages/sandbox` ships an `@openharness/sandbox`
npm package that builds & manages sandbox containers (`oh run <name>`,
`oh shell <name>`). Its `oh shell` subcommand opens an *interactive*
login shell and does not accept a passthrough command, so the wrapper
here goes straight to `docker exec` instead — same effect, no shell
involved.

## Activation

The plugin is shipped built-in but is **inert by default**: with no
`RALPH_SANDBOX_NAME` set in the environment, `register()` is a no-op
and the noop sandbox stays active. Users opt in by exporting:

    export RALPH_SANDBOX_NAME=my-sandbox       # required
    export RALPH_SANDBOX_USER=sandbox          # optional, default 'sandbox'
    export RALPH_SANDBOX_WORKDIR=/home/sandbox/workspace  # optional

then starting ralph as usual. The plugin pipeline picks the sandbox up
on next session_start.

## Container name validation

Only alphanumeric characters, dash, dot, and underscore are allowed in
the container name. Shell metacharacters are rejected to prevent
command injection via `docker exec`.

## Lifecycle

- setup(): runs `docker exec <container> true` as a health check.
  Logs a warning on failure but does not raise — the container may
  start after ralph.
- teardown(): no-op. Long-lived containers across sessions are
  intentional — destroying them would defeat the point of warm sandboxing.
"""
from __future__ import annotations

import os
import re
import subprocess
from typing import Final

from lib.plugin_api import IterationContext, PluginAPI

_DEFAULT_USER: Final[str] = "sandbox"
_DEFAULT_WORKDIR: Final[str] = "/home/sandbox/workspace"

_VALID_CONTAINER_RE: Final = re.compile(r"^[\w.-]+$")


class DockerBridgeSandbox:
    name = "docker-bridge"

    def __init__(self, container: str, user: str, workdir: str) -> None:
        self._container = container
        self._user = user
        self._workdir = workdir

    def wrap(self, cmd: list[str], ctx: IterationContext) -> list[str]:
        # Mirrors @openharness/sandbox `execCmd()` shape: `docker exec
        # --user <u> -w <wd> <name> <command...>`. No `-it`: ralph runs
        # the model in `--print` mode, which doesn't need a tty.
        return [
            "docker",
            "exec",
            "--user",
            self._user,
            "-w",
            self._workdir,
            self._container,
            *cmd,
        ]

    def setup(self, ctx: IterationContext) -> None:
        try:
            subprocess.run(
                ["docker", "exec", self._container, "true"],
                capture_output=True,
                text=True,
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            import sys
            print(
                f"[plugin/WARN] docker-bridge: container '{self._container}' "
                f"health check failed: {exc.stderr.strip()}" if exc.stderr else str(exc),
                file=sys.stderr,
                flush=True,
            )

    def teardown(self, ctx: IterationContext) -> None:
        return None


def register(api: PluginAPI) -> None:
    container = os.environ.get("RALPH_SANDBOX_NAME", "").strip()
    if not container:
        # Inert: no sandbox name → leave the noop default in place
        return

    if not _VALID_CONTAINER_RE.match(container):
        api.notify(
            f"docker-bridge: invalid container name '{container}' "
            f"(only alphanumeric, dash, dot, underscore allowed)",
            level="error",
        )
        return

    user = os.environ.get("RALPH_SANDBOX_USER", "").strip() or _DEFAULT_USER
    workdir = os.environ.get("RALPH_SANDBOX_WORKDIR", "").strip() or _DEFAULT_WORKDIR

    api.register_sandbox(DockerBridgeSandbox(container, user, workdir))
    api.notify(
        f"docker-bridge: wrapping iterations into container '{container}' "
        f"(user={user}, workdir={workdir})"
    )
