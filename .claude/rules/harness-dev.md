# Harness CLI Development Rules

## Release Rule

After every code commit, bump version and reinstall locally:

```bash
# Python project
pip install -e ".[dev]"

# Node.js project
pnpm link --global
```

The installed CLI must always match the committed code. No exceptions.
