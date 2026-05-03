"""Phase management logic — auto-split, circuit breaker.

Migrated from ralph-phases.sh to enable testable, typed phase decisions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def check_circuit_breaker(
    consecutive_failures: int,
    threshold: int = 3,
) -> dict[str, Any]:
    """Check if consecutive phase failures exceed the circuit breaker threshold.

    Returns {"consecutive_failures": int, "should_halt": bool}.
    """
    return {
        "consecutive_failures": consecutive_failures,
        "should_halt": consecutive_failures >= threshold,
    }


def auto_split_phase(
    prd_path: Path,
    manifest_path: Path | None = None,
    phases_dir: Path | None = None,
    phase_num: int = 1,
    phase_branch: str = "",
) -> dict[str, Any]:
    """Split remaining pending stories into individual sub-phase PRDs.

    Triggered when a phase exhausts iterations with <= 3 pending stories.
    Creates individual prd.json files for each pending story and updates
    the manifest.

    Returns {"split": bool, "new_total_phases": int, "sub_phases": list[str]}.
    """
    if not prd_path or not prd_path.exists():
        return {"split": False, "new_total_phases": 0, "sub_phases": []}

    try:
        prd = json.loads(prd_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return {"split": False, "new_total_phases": 0, "sub_phases": []}

    pending = [s for s in prd.get("userStories", []) if not s.get("passes") and not s.get("skipped")]

    if len(pending) > 3:
        return {"split": False, "new_total_phases": 0, "sub_phases": []}

    if not phases_dir:
        phases_dir = prd_path.parent / "phases"
    phases_dir.mkdir(parents=True, exist_ok=True)

    sub_phases: list[str] = []
    base_branch = prd.get("branchName", phase_branch)

    for i, story in enumerate(pending):
        sub_prd = {
            "projectName": prd.get("projectName", ""),
            "branchName": base_branch,
            "userStories": [story],
        }
        phase_name = f"phase-{phase_num}-split-{i + 1}"
        sub_path = phases_dir / f"{phase_name}.json"
        tmp = sub_path.with_suffix(sub_path.suffix + ".tmp")
        try:
            tmp.write_text(json.dumps(sub_prd, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.rename(sub_path)
        except Exception:
            tmp.unlink(missing_ok=True)
            continue
        sub_phases.append(str(sub_path))

    # Update manifest if provided
    new_total = phase_num + len(sub_phases)
    if manifest_path and manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            original_total = manifest.get("totalPhases", phase_num)
            manifest["totalPhases"] = original_total + len(sub_phases)
            tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
            try:
                tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp.rename(manifest_path)
            except Exception:
                tmp.unlink(missing_ok=True)
        except (json.JSONDecodeError, FileNotFoundError):
            pass

    return {
        "split": True,
        "new_total_phases": new_total,
        "sub_phases": sub_phases,
    }
