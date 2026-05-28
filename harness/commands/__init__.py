"""CLI subcommands for harness."""

from __future__ import annotations

from harness.commands.init import register_init
from harness.commands.import_cmd import register_import
from harness.commands.new import register_new
from harness.commands.plan import register_plan
from harness.commands.run import register_run
from harness.commands.implement import register_implement
from harness.commands.status import register_status
from harness.commands.logs import register_logs
from harness.commands.audit import register_audit
from harness.commands.sync import register_sync
from harness.commands.sync_skills import register_sync_skills
from harness.commands.bootstrap import register_bootstrap
from harness.commands.recover import register_recover
from harness.commands.doctor import register_doctor
from harness.commands.context import register_context
from harness.commands.wiki import register_wiki
from harness.commands.dashboard import register_dashboard
from harness.commands.config import register_config
from harness.commands.lifecycle import register_lifecycle
from harness.commands.daemon import register_daemon

__all__ = [
    "register_init",
    "register_import",
    "register_new",
    "register_plan",
    "register_run",
    "register_implement",
    "register_status",
    "register_logs",
    "register_audit",
    "register_sync",
    "register_bootstrap",
    "register_recover",
    "register_doctor",
    "register_context",
    "register_wiki",
    "register_dashboard",
    "register_config",
    "register_lifecycle",
    "register_daemon",
]
