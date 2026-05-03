"""Cross-platform system health checks (disk, memory).

Replaces macOS-specific `vm_stat` and `stat -f %m` with Python abstractions
that work identically on macOS and Linux.
"""

from __future__ import annotations

import platform
import shutil
from pathlib import Path


def get_disk_free_mb(path: Path) -> int:
    """Return free disk space in MB for the filesystem containing *path*.

    Uses shutil.disk_usage which works on both macOS and Linux.
    """
    usage = shutil.disk_usage(str(path))
    return usage.free // (1024 * 1024)


def get_memory_free_mb() -> int:
    """Return approximate free memory in MB.

    macOS: parses vm_stat output (page size aware).
    Linux: reads /proc/meminfo MemAvailable.
    """
    system = platform.system()
    if system == "Darwin":
        return _macos_memory_free_mb()
    elif system == "Linux":
        return _linux_memory_free_mb()
    else:
        return -1  # unknown platform


def _macos_memory_free_mb() -> int:
    """Parse vm_stat for macOS memory info."""
    try:
        import subprocess
        result = subprocess.run(
            ["vm_stat"], capture_output=True, text=True, timeout=5
        )
        if result.returncode != 0:
            return -1

        # Extract page size
        page_size = 4096  # default
        for line in result.stdout.split("\n"):
            if "page size" in line:
                try:
                    page_size = int(line.split("page size of ")[1].split(" ")[0])
                except (IndexError, ValueError):
                    pass
                break

        # Extract page counts
        pages = {}
        for line in result.stdout.split("\n"):
            if ":" in line:
                key = line.split(":")[0].strip()
                try:
                    val = int(line.split(":")[1].strip().rstrip("."))
                    pages[key] = val
                except ValueError:
                    pass

        free = pages.get("Pages free", 0)
        purgeable = pages.get("Pages purgeable", 0)
        speculative = pages.get("Pages speculative", 0)
        inactive = pages.get("Pages inactive", 0)

        total_bytes = (free + purgeable + speculative + inactive) * page_size
        return total_bytes // (1024 * 1024)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return -1


def _linux_memory_free_mb() -> int:
    """Read /proc/meminfo for Linux memory info."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    # Value is in kB
                    kb = int(line.split()[1])
                    return kb // 1024
        return -1
    except (FileNotFoundError, OSError, ValueError, IndexError):
        return -1
