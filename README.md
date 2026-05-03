# Harness CLI

Open Harness CLI — autonomous agent orchestration toolkit.

## Installation

```bash
pip install -e ".[dev]"
```

## Quick Start

```bash
# Initialize a workspace
harness init ~/my-workspace
cd ~/my-workspace

# Create a new project
harness new my-app

# Run the Ralph loop
harness run my-app
```

## Commands

| Command | Description |
|---------|-------------|
| `harness init [path]` | Initialize a harness workspace |
| `harness new <name>` | Create a new project in the workspace |
| `harness run [project]` | Run the Ralph loop on a project |
| `harness status [project]` | Show session state and progress |
| `harness logs [project]` | Tail progress.txt |
| `harness audit [project]` | Show tool audit log |
| `harness bootstrap [project]` | Self-healing infrastructure check |
| `harness doctor` | Diagnose common issues |
| `harness recover [project]` | Trigger recovery mode for current story |
| `harness sync [project]` | Sync .ralph/ templates to project .ralph/ |

## Command Details

### `harness init`

Initialize a harness workspace with built-in or custom templates.

```bash
harness init [path] [--template TEMPLATE] [--force]
```

- `path` — Target directory (default: current directory)
- `--template` — Custom workspace source directory
- `--force` — Overwrite existing files

### `harness new`

Create a new project in the workspace.

```bash
harness new <name>
```

- `name` — Project name

### `harness run`

Run the Ralph loop on a project.

```bash
harness run [project] [max_iterations] [--tool {amp,claude}] [--manifest MANIFEST] [--phase PHASE] [--no-overseer]
```

- `project` — Project name (default: from `.env.harness` or current directory)
- `max_iterations` — Maximum iterations (default: 10)
- `--tool` — AI tool to use (default: `claude`)
- `--manifest` — Multi-phase manifest JSON file
- `--phase` — Run a specific phase only
- `--no-overseer` — Do not launch the overseer daemon

### `harness status`

Show the current session state and progress for a project.

```bash
harness status [project]
```

### `harness logs`

Tail the progress log for a project.

```bash
harness logs [project] [-n LINES] [--follow]
```

- `-n` — Number of lines to show (default: 50)
- `--follow` — Follow output like `tail -f`

### `harness audit`

Show the tool audit log.

```bash
harness audit [project] [-n COUNT] [--blocked-only]
```

- `-n` — Number of entries (default: 10)
- `--blocked-only` — Show only blocked operations

### `harness bootstrap`

Run self-healing infrastructure checks.

```bash
harness bootstrap [project]
```

### `harness doctor`

Diagnose common workspace and environment issues.

```bash
harness doctor
```

### `harness recover`

Trigger recovery mode for the current story.

```bash
harness recover [project]
```

### `harness sync`

Sync `.ralph/` templates to a project's `.ralph/` directory.

```bash
harness sync [project]
```

## Development

```bash
# Run tests
pytest

# Run tests with coverage
pytest --cov=harness --cov-report=html

# Recompile .ralph plugins to Cython .so (runs automatically via pre-commit)
python scripts/compile_ralph_lib.py
```

## License

MIT
