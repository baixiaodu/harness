"""harness doctor — diagnose common issues."""

from __future__ import annotations

import argparse
import shutil
import sys

from harness.colors import ok, error, warn, bold
from harness.discovery import find_templates_dir


def register_doctor(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("doctor", help="Diagnose common issues")
    parser.set_defaults(func=handle_doctor)


def handle_doctor(args: argparse.Namespace) -> int:
    checks = {
        "claude": "Claude CLI",
        "jq": "jq (JSON processor)",
        "tmux": "tmux (terminal multiplexer)",
        "node": "Node.js",
        "docker": "Docker",
    }

    results = []
    all_ok = True

    for cmd, label in checks.items():
        found = shutil.which(cmd) is not None
        results.append((label, ok("found") if found else error("missing")))
        if not found:
            all_ok = False

    templates = find_templates_dir()
    if templates:
        results.append((".ralph/ templates", ok(f"{templates}")))
    else:
        results.append((".ralph/ templates", error("not found")))
        all_ok = False

    print(bold("\nHarness Doctor\n"))
    for label, status in results:
        print(f"  {label:<25} {status}")
    print()

    if not all_ok:
        print(warn("Some dependencies are missing. Install them and run 'harness doctor' again."))
        return 1

    print(ok("All checks passed. Harness is ready to go."))
    return 0
