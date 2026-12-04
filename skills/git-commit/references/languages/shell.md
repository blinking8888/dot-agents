# Shell / Bash Pre-Commit Checks

## Core Tools

| Tool | Purpose | Install |
|------|---------|---------|
| `shellcheck` | Static analysis | `brew install shellcheck` / `apt install shellcheck` |
| `shfmt` | Format | `brew install shfmt` / `go install mvdan.cc/sh/v3/cmd/shfmt@latest` |
| `bats` | Test | `brew install bats-core` |

## Recommended Pre-Commit Hooks

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/shellcheck-py/shellcheck-py
    rev: v0.10.0.1
    hooks:
      - id: shellcheck
        args: [-x, -e, SC2034, -e, SC2155]  # exclude: unused vars, declare+assign

  - repo: https://github.com/pre-commit/mirrors-shfmt
    rev: v3.8.0
    hooks:
      - id: shfmt
        args: [-i, "2", -ci, -sr]  # 2-space indent, case indent, redirect space
        # args: [-i, "2", -ci, -sr, -w]  # to auto-fix

  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      - id: check-shebang-scripts-are-executable
      - id: check-executables-have-shebangs
```

## Shellcheck Config (`.shellcheckrc`)

```ini
# .shellcheckrc
# Disable specific checks project-wide
disable=SC2034,SC2155
# SC2034: variable appears unused (often used by sourced scripts)
# SC2155: declare and assign separately (style preference)

# Or per-file in script:
# shellcheck disable=SC2034
```

## Quick Local Commands

```bash
# Lint
shellcheck -x script.sh

# Lint all .sh files
find . -name '*.sh' -exec shellcheck -x {} +

# Format check
shfmt -d -i 2 -ci -sr script.sh

# Auto-format
shfmt -w -i 2 -ci -sr script.sh

# Run tests
bats test/*.bats
```

## Editor Integration

### VS Code (`settings.json`)

```json
{
  "shellcheck.enable": true,
  "shellcheck.excludePatterns": [],
  "shfmt.flags": ["-i", "2", "-ci", "-sr"],
  "editor.formatOnSave": true,
  "[shellscript]": {
    "editor.defaultFormatter": "foxundermoon.shell-format"
  }
}
```

### Neovim (lazy.nvim)

```lua
{
  "stevearc/conform.nvim",
  opts = {
    formatters_by_ft = {
      sh = { "shfmt" },
      bash = { "shfmt" },
    },
    formatters = {
      shfmt = {
        prepend_args = { "-i", "2", "-ci", "-sr" },
      },
    },
  },
},
{
  "mfussenegger/nvim-lint",
  opts = {
    linters_by_ft = {
      sh = { "shellcheck" },
      bash = { "shellcheck" },
    },
  },
}
```

## CI Pipeline (GitHub Actions)

```yaml
# .github/workflows/shell.yml
name: Shell
on: [push, pull_request]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: sudo apt-get update && sudo apt-get install -y shellcheck shfmt bats
      - run: find . -name '*.sh' -exec shellcheck -x {} +
      - run: find . -name '*.sh' -exec shfmt -d -i 2 -ci -sr {} +
      - run: bats test/*.bats
```

## Best Practices

1. **Always use `set -euo pipefail`** at top of scripts
2. **Quote variables**: `"$var"` not `$var`
3. **Use `shellcheck` directives** for intentional suppressions:
   ```bash
   # shellcheck disable=SC2086
   cmd $unquoted_var
   ```
4. **Shebang**: `#!/usr/bin/env bash` (portable)
5. **Functions over scripts** when possible (testable, reusable)