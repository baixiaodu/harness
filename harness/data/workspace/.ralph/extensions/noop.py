"""Default sandbox plugin: passthrough wrapper, no setup/teardown.

This is the safe default that ships with Ralph. With only this plugin
loaded, the runner behaves exactly as it did before the plugin pipeline
existed — the wrapper command vector is empty, so `claude` is exec'd
directly.

Authoring reference: every plugin file in `extensions/`, `~/.harness/extensions/`,
or `<project>/.harness/plugins/extensions/` must export a top-level
`register(api)` function. See `lib/plugin_api.py` for the full contract.
"""
from __future__ import annotations

from lib.plugin_api import IterationContext, PluginAPI


class NoopSandbox:
    name = "noop"

    def wrap(self, cmd: list[str], ctx: IterationContext) -> list[str]:
        return cmd

    def setup(self, ctx: IterationContext) -> None:
        return None

    def teardown(self, ctx: IterationContext) -> None:
        return None


def register(api: PluginAPI) -> None:
    # Intentionally a no-op: the PluginRegistry constructor already installs
    # an internal noop sandbox as the default. If this function called
    # `api.register_sandbox(NoopSandbox())` unconditionally, it would clobber
    # any opt-in sandbox plugin (e.g. docker_bridge.py) that loaded earlier
    # in alphabetical discovery order. Keep this file as an authoring
    # reference for the SandboxPlugin contract, not an active registration.
    return None
