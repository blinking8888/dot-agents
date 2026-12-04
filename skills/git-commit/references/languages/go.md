# Go Pre-Commit Checks

## Core Tools

| Tool | Purpose | Install |
|------|---------|---------|
| `gofmt` / `gofumpt` | Format | Built-in / `go install mvdan.cc/gofumpt@latest` |
| `go vet` | Static analysis | Built-in |
| `staticcheck` | Advanced lint | `go install honnef.co/go/tools/cmd/staticcheck@latest` |
| `golangci-lint` | Unified linter | `go install github.com/golangci/golangci-lint/cmd/golangci-lint@latest` |
| `go test` | Test | Built-in |
| `govulncheck` | Vulnerability scan | `go install golang.org/x/vuln/cmd/govulncheck@latest` |
| `go mod tidy` | Clean deps | Built-in |

## Recommended Pre-Commit Hooks

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/golangci/golangci-lint
    rev: v1.60.0
    hooks:
      - id: golangci-lint
        args: [--timeout=3m]
        # or use config file: args: [-c, .golangci.yml]

  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      - id: go-mod-tidy
      - id: go-fmt
      - id: go-vet
      - id: go-build
        args: [./...]

  - repo: local
    hooks:
      - id: govulncheck
        name: govulncheck
        entry: govulncheck
        language: system
        types: [go]
        pass_filenames: false
        args: [./...]
```

## golangci-lint Config (`.golangci.yml`)

```yaml
# .golangci.yml
run:
  timeout: 3m
  go: "1.22"
  modules-download-mode: readonly

linters:
  enable:
    - govet
    - staticcheck
    - errcheck
    - gosec
    - bodyclose
    - copyloopvar
    - depguard
    - dogsled
    - dupl
    - exhaustive
    - exhaustive_enforce
    - fatcontext
    - gochecknoinits
    - gocognit
    - goconst
    - gocritic
    - gocyclo
    - godot
    - godox
    - goerr113
    - gofmt
    - gofumpt
    - goheader
    - goimports
    - gomnd
    - goprintffuncname
    - gosec
    - gosimple
    - govet
    - grouper
    - importas
    - inamedparam
    - interfacebloat
    - ipsql
    - lll
    - maintidx
    - makezero
    - misspell
    - musttag
    - nakedret
    - nestif
    - nilerr
    - nilnil
    - nlreturn
    - noctx
    - nolintlint
    - nosprintfhostport
    - paralleltest
    - perfsprint
    - prealloc
    - predeclared
    - promlinter
    - reassign
    - revive
    - ruler
    - staticcheck
    - tagliatelle
    - tenv
    - testifylint
    - testpackage
    - thelper
    - tparallel
    - unconvert
    - unparam
    - unused
    - usestdlibvars
    - varcheck
    - wastedassign
    - whitespace
  disable:
    - wsl
    - funlen
    - lll  # if line length handled by formatter

linters-settings:
  gocyclo:
    min-complexity: 15
  goconst:
    min-len: 3
    min-occurrences: 3
  gocritic:
    enabled-tags:
      - diagnostic
      - experimental
      - opinionated
      - performance
      - style
    disabled-checks:
      - dupImport
      - ifElseChain
      - singleCaseSwitch
  gosec:
    excludes:
      - G104  # errors unhandled (often intentional)
      - G115  # integer overflow (often intentional)
  lll:
    line-length: 120
  maintidx:
    threshold: 20
  cyclop:
    max-complexity: 15
  dupl:
    threshold: 100
  funlen:
    lines: 100
    statements: 50

issues:
  exclude-rules:
    - path: _test\.go
      linters:
        - gosec
        - goconst
        - dupl
        - funlen
    - path: vendor/
      text: ".*"
  max-issues-per-linter: 0
  max-same-issues: 0
```

## Quick Local Commands

```bash
# Format
gofmt -l .          # list unformatted
gofmt -w .          # auto-format
# or stricter:
gofumpt -l .
gofumpt -w .

# Vet
go vet ./...

# Staticcheck
staticcheck ./...

# Unified lint (recommended)
golangci-lint run

# Tests
go test ./...
go test -race ./...      # race detector
go test -cover ./...     # coverage

# Tidy modules
go mod tidy

# Vulnerability scan
govulncheck ./...

# All checks (CI)
gofmt -l . && go vet ./... && golangci-lint run && go test -race ./... && govulncheck ./...
```

## Editor Integration

### VS Code (`settings.json`)

```json
{
  "go.formatTool": "gofumpt",
  "go.lintTool": "golangci-lint",
  "go.lintFlags": ["--fast"],
  "go.vetFlags": ["all"],
  "go.testFlags": ["-race"],
  "editor.formatOnSave": true,
  "editor.codeActionsOnSave": {
    "source.organizeImports": "explicit"
  },
  "[go]": {
    "editor.defaultFormatter": "golang.go"
  }
}
```

### Neovim (lazy.nvim)

```lua
{
  "stevearc/conform.nvim",
  opts = {
    formatters_by_ft = {
      go = { "gofumpt", "goimports" },
    },
  },
},
{
  "mfussenegger/nvim-lint",
  opts = {
    linters_by_ft = {
      go = { "golangcilint" },
    },
  },
},
{
  "nvim-treesitter/nvim-treesitter",
  opts = { ensure_installed = { "go", "gomod", "gowork", "gosum" } },
}
```

## CI Pipeline (GitHub Actions)

```yaml
# .github/workflows/go.yml
name: Go
on: [push, pull_request]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-go@v5
        with:
          go-version: '1.22'
      - uses: golangci/golangci-lint-action@v6
        with:
          version: v1.60
      - run: go mod tidy
      - run: go vet ./...
      - run: go test -race ./...
      - run: go install golang.org/x/vuln/cmd/govulncheck@latest
      - run: govulncheck ./...
```

## Pre-Commit Performance

- `gofmt` / `gofumpt` — ~0.1-0.5s
- `go vet` — ~0.5-2s
- `golangci-lint` — ~5-15s (use `--fast` for subset)
- Run `gofmt` + `go vet` in pre-commit, `golangci-lint` + `test -race` + `govulncheck` in `pre-push` or CI

## Go Workspaces (Multi-Module)

```bash
# Check all modules in workspace
go work sync
go vet ./...
golangci-lint run ./...
go test -race ./...

# CI: use go work
# In Dockerfile:
# COPY go.work go.work.sum ./
# COPY pkg/ pkg/
# COPY services/ services/
# RUN go work sync
```

## Common Patterns

### Ignore Generated Files

```yaml
# .golangci.yml
issues:
  exclude-rules:
    - path: zz_generated\.go
      text: ".*"
    - path: _mock\.go
      text: ".*"
```

### Allow Specific Lints

```go
//nolint:gosec // G104: error intentionally ignored
_ = os.Remove(path)
```

### Test Helpers

```go
// testutil/assert.go
package testutil

import "testing"

func NoError(t *testing.T, err error) {
    t.Helper()
    if err != nil {
        t.Fatalf("unexpected error: %v", err)
    }
}
```