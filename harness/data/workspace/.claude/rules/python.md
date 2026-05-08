---
id: python
name: Python
description: Python type hints and testing rules
match:
  files:
    - pyproject.toml
    - requirements.txt
    - setup.py
quality_gates:
  - id: pytest
    scope: all
    keywords:
      - test
      - pytest
      - coverage
    message: "Python project — acceptance criteria should include pytest / test coverage"
    required_criterion: "Run pytest and ensure test coverage meets thresholds"
prompt_rules:
  - Type hints on all public function signatures
  - Run pytest and mypy / ruff before marking passes:true
  - One test file per logical change; descriptive test names
---

# Python

Python 项目的类型提示与测试规范。

## Prompt Rules

- Type hints on all public function signatures
- Run `pytest` and `mypy` / `ruff` before marking `passes:true`
- One test file per logical change; descriptive test names

## Quality Gates

| Gate | Scope | Keywords | Message |
|------|-------|----------|---------|
| pytest | all | `test`, `pytest`, `coverage` | acceptance criteria should include pytest / test coverage |
