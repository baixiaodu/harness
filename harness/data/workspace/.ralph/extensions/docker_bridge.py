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

## What it does NOT do

- Does **not** start the container. The container must already be
  running (`oh run <name>` or `docker compose up`). If it isn't,
  `docker exec` will fail and Ralph treats that iteration as a crash.
- Does **not** stop / clean up the container on `session_end`. Long-
  lived containers across sessions are intentional — destroying them
  would defeat the point of warm sandboxing.

These are deliberate omissions for the tracer-bullet release. Future
revisions can layer auto-start / health-check on top without changing
the public contract.
"""
from __future__ import annotations

import os
from typing import Final

from lib.plugin_api import IterationContext, PluginAPI

_DEFAULT_USER: Final[str] = "sandbox"
_DEFAULT_WORKDIR: Final[str] = "/home/sandbox/workspace"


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
        return None

    def teardown(self, ctx: IterationContext) -> None:
        return None


def register(api: PluginAPI) -> None:
    container = os.environ.get("RALPH_SANDBOX_NAME", "").strip()
    if not container:
        # Inert: no sandbox name → leave the noop default in place
        return

    user = os.environ.get("RALPH_SANDBOX_USER", "").strip() or _DEFAULT_USER
    workdir = os.environ.get("RALPH_SANDBOX_WORKDIR", "").strip() or _DEFAULT_WORKDIR

    api.register_sandbox(DockerBridgeSandbox(container, user, workdir))
    api.notify(
        f"docker-bridge: wrapping iterations into container '{container}' "
        f"(user={user}, workdir={workdir})"
    )
