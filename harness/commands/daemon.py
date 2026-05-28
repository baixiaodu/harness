"""harness daemon — local agent runtime daemon.

Modeled after multica's daemon:
  - Registers itself as a runtime with the harness_platform backend
  - Sends periodic heartbeats to stay online
  - Runs a local HTTP health endpoint for status checks

Usage:
    harness daemon start [--foreground] [--server-url URL] [--token TOKEN]
    harness daemon stop
    harness daemon status
    harness daemon restart
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.client import HTTPConnection
from pathlib import Path

import urllib.request


DEFAULT_HEALTH_PORT = 19514
HEARTBEAT_INTERVAL = 30.0
DAEMON_ID_FILE = "daemon.id"


def _daemon_dir() -> Path:
    return Path.home() / ".config" / "harness"


def _daemon_id_path() -> Path:
    return _daemon_dir() / DAEMON_ID_FILE


def _ensure_daemon_id() -> str:
    path = _daemon_id_path()
    if path.exists():
        data = path.read_text(encoding="utf-8").strip()
        if data:
            return data
    daemon_id = str(uuid.uuid4())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(daemon_id, encoding="utf-8")
    return daemon_id


def _health_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/health"


def _check_health(port: int, timeout: float = 2.0) -> dict:
    try:
        req = urllib.request.Request(_health_url(port), method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {"status": "stopped"}


def _resolve_token(cmd_token: str) -> str | None:
    """Resolve auth token from CLI flag, env var, or local config file."""
    if cmd_token:
        return cmd_token
    env_token = os.environ.get("HARNESS_PLATFORM_TOKEN", "")
    if env_token:
        return env_token
    config_path = _daemon_dir() / "platform.json"
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            return data.get("token", "")
        except Exception:
            pass
    return None


def _api_post_json(url: str, body: dict, token: str | None = None) -> dict | None:
    try:
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body_text = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else ""
        print(f"HTTP {e.code}: {body_text}", file=sys.stderr)
        return None
    except Exception:
        return None


def _detect_agent_version(path: str) -> str | None:
    """Run <path> --version and return the version string."""
    try:
        result = subprocess.run(
            [path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            return result.stdout.strip().splitlines()[0].strip()
    except Exception:
        pass
    return None


def detect_local_agents() -> list[dict]:
    """Probe local machine for installed coding agent CLIs.

    Returns a list of {provider, name, version} dicts.
    """
    candidates = [
        ("claude", "claude"),
        ("codex", "codex"),
        ("cursor", "cursor-agent"),
        ("openclaw", "openclaw"),
        ("opencode", "opencode"),
        ("hermes", "hermes"),
        ("gemini", "gemini"),
        ("kimi", "kimi"),
        ("kiro", "kiro-cli"),
    ]
    found: list[dict] = []
    host = socket.gethostname()
    for provider, cmd in candidates:
        try:
            path = subprocess.run(
                ["which", cmd],
                capture_output=True,
                text=True,
                timeout=2,
            ).stdout.strip()
            if not path:
                continue
        except Exception:
            continue

        version = _detect_agent_version(path)
        if version:
            found.append({
                "provider": provider,
                "name": f"{provider.capitalize()} ({host})",
                "version": version,
            })
    return found


# ---------------------------------------------------------------------------
# CLI registration
# ---------------------------------------------------------------------------


def register_daemon(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("daemon", help="Control the local agent runtime daemon")
    sub = parser.add_subparsers(dest="daemon_command", help="Daemon commands")

    start = sub.add_parser("start", help="Start the daemon")
    start.add_argument("--foreground", action="store_true", help="Run in foreground")
    start.add_argument("--server-url", default="http://127.0.0.1:8000", help="Platform server URL")
    start.add_argument("--health-port", type=int, default=DEFAULT_HEALTH_PORT, help="Local health port")
    start.add_argument("--workspace-id", default="", help="Workspace ID to bind to")
    start.add_argument("--name", default="", help="Runtime display name (defaults to hostname)")
    start.add_argument("--provider", default="harness", help="Provider name")
    start.add_argument("--token", default="", help="Platform auth token (or set HARNESS_PLATFORM_TOKEN)")
    start.set_defaults(func=handle_daemon_start)

    stop = sub.add_parser("stop", help="Stop the daemon")
    stop.add_argument("--health-port", type=int, default=DEFAULT_HEALTH_PORT)
    stop.set_defaults(func=handle_daemon_stop)

    status = sub.add_parser("status", help="Show daemon status")
    status.add_argument("--health-port", type=int, default=DEFAULT_HEALTH_PORT)
    status.set_defaults(func=handle_daemon_status)

    restart = sub.add_parser("restart", help="Restart the daemon")
    restart.add_argument("--foreground", action="store_true", help="Run in foreground")
    restart.add_argument("--server-url", default="http://127.0.0.1:8000", help="Platform server URL")
    restart.add_argument("--health-port", type=int, default=DEFAULT_HEALTH_PORT)
    restart.add_argument("--workspace-id", default="", help="Workspace ID to bind to")
    restart.add_argument("--name", default="", help="Runtime display name")
    restart.add_argument("--provider", default="harness", help="Provider name")
    restart.add_argument("--token", default="", help="Platform auth token")
    restart.set_defaults(func=handle_daemon_restart)


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def handle_daemon_start(args: argparse.Namespace) -> int:
    if args.foreground:
        return _run_daemon_foreground(args)
    return _run_daemon_background(args)


def handle_daemon_stop(args: argparse.Namespace) -> int:
    port = args.health_port
    health = _check_health(port)
    if health.get("status") != "running":
        print("Daemon is not running.", file=sys.stderr)
        return 0

    pid = health.get("pid", 0)
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=2)
        conn.request("POST", "/shutdown")
        resp = conn.getresponse()
        conn.close()
        if 200 <= resp.status < 300:
            print(f"Daemon (pid {pid}) shutting down...")
            return 0
    except Exception as e:
        print(f"Graceful shutdown failed: {e}", file=sys.stderr)

    # Fallback: kill the process
    try:
        os.kill(pid, signal.SIGTERM)
        print(f"Sent SIGTERM to daemon (pid {pid}).")
    except ProcessLookupError:
        print("Daemon process not found.", file=sys.stderr)
    return 0


def handle_daemon_status(args: argparse.Namespace) -> int:
    port = args.health_port
    health = _check_health(port)
    if health.get("status") != "running":
        print("Daemon: stopped")
        return 0
    print(f"Daemon: running (pid {health.get('pid')}, uptime {health.get('uptime')})")
    print(f"  Server: {health.get('server_url')}")
    print(f"  Device: {health.get('device_name')}")
    print(f"  Runtime: {health.get('runtime_id', 'N/A')}")
    return 0


def handle_daemon_restart(args: argparse.Namespace) -> int:
    handle_daemon_stop(args)
    # Wait a moment for shutdown
    for _ in range(10):
        health = _check_health(args.health_port)
        if health.get("status") != "running":
            break
        time.sleep(0.5)
    return handle_daemon_start(args)


# ---------------------------------------------------------------------------
# Background launcher
# ---------------------------------------------------------------------------


def _run_daemon_background(args: argparse.Namespace) -> int:
    port = args.health_port
    health = _check_health(port)
    if health.get("status") == "running":
        print(f"Daemon is already running (pid {health.get('pid')}). Use 'daemon restart' to restart.", file=sys.stderr)
        return 1

    exe = sys.executable
    cmd = [
        exe, "-m", "harness", "daemon", "start", "--foreground",
        "--server-url", args.server_url,
        "--health-port", str(port),
    ]
    if args.workspace_id:
        cmd += ["--workspace-id", args.workspace_id]
    if args.name:
        cmd += ["--name", args.name]
    if args.token:
        cmd += ["--token", args.token]

    log_dir = _daemon_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "daemon.log"

    with open(log_file, "a") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=lf, start_new_session=True)

    # Poll until ready
    deadline = time.time() + 15
    while time.time() < deadline:
        time.sleep(0.5)
        health = _check_health(port)
        if health.get("status") == "running":
            print(f"Daemon started (pid {health.get('pid')}).")
            print(f"Logs: {log_file}")
            return 0

    print(f"Daemon may not have started. Check logs:\n  {log_file}", file=sys.stderr)
    return 0


# ---------------------------------------------------------------------------
# Foreground daemon loop
# ---------------------------------------------------------------------------


def _run_daemon_foreground(args: argparse.Namespace) -> int:
    from http.server import BaseHTTPRequestHandler, HTTPServer

    server_url = args.server_url.rstrip("/")
    health_port = args.health_port
    workspace_id = args.workspace_id
    name = args.name or socket.gethostname()
    daemon_id = _ensure_daemon_id()
    token = _resolve_token(args.token)

    if not token:
        print(
            "No auth token found. Provide via --token, HARNESS_PLATFORM_TOKEN env, or run 'harness login'.",
            file=sys.stderr,
        )
        return 1

    if not workspace_id:
        print("--workspace-id is required. Use 'harness workspace list' to find your workspace ID.", file=sys.stderr)
        return 1

    # Detect local agents
    agents = detect_local_agents()
    if not agents:
        # Fallback: register a single harness runtime even if no agent CLI found
        agents = [{
            "provider": "harness",
            "name": f"Harness ({socket.gethostname()})",
            "version": "",
        }]

    # Build registration payload
    runtimes = []
    for agent in agents:
        runtimes.append({
            "name": agent["name"],
            "provider": agent["provider"],
            "device_info": {
                "hostname": socket.gethostname(),
                "platform": sys.platform,
                "version": agent.get("version", ""),
            },
        })

    register_url = f"{server_url}/api/runtimes/register"
    register_body = {
        "workspace_id": workspace_id,
        "daemon_id": daemon_id,
        "runtime_mode": "local",
        "timezone": _detect_timezone(),
        "runtimes": runtimes,
    }

    runtime_list = _api_post_json(register_url, register_body, token)
    if not runtime_list:
        print(f"Failed to register runtimes with {register_url}", file=sys.stderr)
        return 1

    runtime_ids = [rt["id"] for rt in runtime_list]
    for rt in runtime_list:
        print(f"Runtime registered: {rt['id']} ({rt['provider']})")

    started_at = time.time()
    stop_event = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                payload = json.dumps({
                    "status": "running",
                    "pid": os.getpid(),
                    "uptime": _fmt_duration(time.time() - started_at),
                    "daemon_id": daemon_id,
                    "device_name": name,
                    "server_url": server_url,
                    "runtime_ids": runtime_ids,
                    "agents": [rt["provider"] for rt in runtime_list],
                })
                self.wfile.write(payload.encode())
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path == "/shutdown":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"shutting down"}')
                threading.Thread(target=stop_event.set, daemon=True).start()
            else:
                self.send_error(404)

        def log_message(self, format, *args):
            pass  # Silent

    httpd = HTTPServer(("127.0.0.1", health_port), Handler)
    http_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    http_thread.start()
    print(f"Health server listening on 127.0.0.1:{health_port}")

    # Heartbeat loop — one goroutine per runtime
    def heartbeat_for(runtime_id: str):
        url = f"{server_url}/api/runtimes/{runtime_id}/heartbeat"
        while not stop_event.is_set():
            try:
                _api_post_json(url, {}, token)
            except Exception:
                pass
            stop_event.wait(timeout=HEARTBEAT_INTERVAL)

    for rid in runtime_ids:
        t = threading.Thread(target=heartbeat_for, args=(rid,), daemon=True)
        t.start()

    # Wait for stop
    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass

    print("Daemon stopping...")
    httpd.shutdown()
    return 0


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def _detect_timezone() -> str:
    """Best-effort local timezone detection."""
    import time as _time

    tz = os.environ.get("TZ", "").strip()
    if tz and "/" in tz:
        return tz
    try:
        from pathlib import Path

        tz_data = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if tz_data and "/" in tz_data:
            return tz_data
    except Exception:
        pass
    # Fallback: use localtime offset
    offset = -_time.timezone // 3600
    return f"UTC{offset:+d}"


def _fmt_duration(seconds: float) -> str:
    parts = []
    if seconds >= 3600:
        parts.append(f"{int(seconds // 3600)}h")
        seconds %= 3600
    if seconds >= 60:
        parts.append(f"{int(seconds // 60)}m")
        seconds %= 60
    parts.append(f"{int(seconds)}s")
    return " ".join(parts)
