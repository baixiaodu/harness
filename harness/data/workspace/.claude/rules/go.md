---
id: go
name: Go
description: Go formatting and testing rules
match:
  files:
    - go.mod
quality_gates:
  - id: go-test
    scope: all
    keywords:
      - test
      - go test
    message: "Go project — acceptance criteria should include go test"
    required_criterion: "Run go test ./... and ensure all tests pass"
prompt_rules:
  - go fmt, go vet before any commit
  - go test ./... before marking passes:true
  - Error handling — never swallow errors; return wrapped errors
---

# Go

Go 项目的格式化与测试规范。

## Prompt Rules

- `go fmt`, `go vet` before any commit
- `go test ./...` before marking `passes:true`
- Error handling — never swallow errors; return wrapped errors

## Quality Gates

| Gate | Scope | Keywords | Message |
|------|-------|----------|---------|
| go-test | all | `test`, `go test` | acceptance criteria should include go test |
