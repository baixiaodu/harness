"""Terminal color/formatting helpers (no-deps, optional rich fallback)."""

from __future__ import annotations


def _supports_color() -> bool:
    """Best-effort color support detection."""
    import sys

    if not sys.stdout.isatty():
        return False
    term = __import__("os").environ.get("TERM", "")
    return term != "dumb"


SUPPORTS_COLOR = _supports_color()


class Colors:
    """ANSI color codes."""

    GREEN = "\033[32m" if SUPPORTS_COLOR else ""
    RED = "\033[31m" if SUPPORTS_COLOR else ""
    YELLOW = "\033[33m" if SUPPORTS_COLOR else ""
    BLUE = "\033[34m" if SUPPORTS_COLOR else ""
    CYAN = "\033[36m" if SUPPORTS_COLOR else ""
    MAGENTA = "\033[35m" if SUPPORTS_COLOR else ""
    BOLD = "\033[1m" if SUPPORTS_COLOR else ""
    DIM = "\033[2m" if SUPPORTS_COLOR else ""
    RESET = "\033[0m" if SUPPORTS_COLOR else ""


def ok(text: str) -> str:
    return f"{Colors.GREEN}{text}{Colors.RESET}"


def error(text: str) -> str:
    return f"{Colors.RED}{text}{Colors.RESET}"


def warn(text: str) -> str:
    return f"{Colors.YELLOW}{text}{Colors.RESET}"


def info(text: str) -> str:
    return f"{Colors.BLUE}{text}{Colors.RESET}"


def bold(text: str) -> str:
    return f"{Colors.BOLD}{text}{Colors.RESET}"


def dim(text: str) -> str:
    return f"{Colors.DIM}{text}{Colors.RESET}"


# Optional rich integration
_RICH_AVAILABLE = False
try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel

    _RICH_AVAILABLE = True
    _console = Console()
except Exception:
    _console = None


def print_table(title: str, columns: list[str], rows: list[list[str]]) -> None:
    """Print a table. Uses rich if available, falls back to plain text."""
    if _RICH_AVAILABLE and _console is not None:
        table = Table(title=title)
        for col in columns:
            table.add_column(col)
        for row in rows:
            table.add_row(*row)
        _console.print(table)
        return
    # Plain fallback
    print(bold(f"\n{title}"))
    print("  " + " | ".join(columns))
    print("  " + "-" * (sum(len(c) for c in columns) + 3 * (len(columns) - 1)))
    for row in rows:
        print("  " + " | ".join(row))
    print()


def print_panel(text: str, title: str | None = None, style: str = "") -> None:
    """Print a panel. Uses rich if available."""
    if _RICH_AVAILABLE and _console is not None:
        _console.print(Panel(text, title=title, border_style=style or None))
        return
    header = f"[{title}]" if title else "---"
    print(f"\n{bold(header)}")
    print(text)
    print("-" * 40)
