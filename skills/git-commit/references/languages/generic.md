# Generic Pre-Commit Checks (Language-Agnostic)

These checks apply to **any** repository regardless of language.

## Core Tools

| Tool | Purpose |
|------|---------|
| `trailing-whitespace` | Remove trailing spaces |
| `end-of-file-fixer` | Ensure files end with newline |
| `check-yaml` | Validate YAML syntax |
| `check-toml` | Validate TOML syntax |
| `check-json` | Validate JSON syntax |
| `check-merge-conflict` | Detect leftover conflict markers |
| `detect-private-key` | Prevent committing SSH keys |
| `detect-aws-credentials` | Prevent committing AWS keys |
| `forbid-new-submodules` | Block submodule additions |
| `check-added-large-files` | Block large files (>500KB default) |
| `check-case-conflict` | Detect case-insensitive filename conflicts |
| `check-symlinks` | Validate symlinks |
| `debug-logger` | Detect `console.log`, `print`, `debugger` |
| `fix-byte-order-marker` | Remove UTF-8 BOM |
| `mixed-line-ending` | Normalize line endings (LF) |

## Recommended Pre-Commit Config

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      # Whitespace & formatting
      - id: trailing-whitespace
        args: [--markdown-linebreak-ext=md]  # allow trailing spaces in MD for line breaks
      - id: end-of-file-fixer
      - id: fix-byte-order-marker
      - id: mixed-line-ending
        args: [--fix=lf]

      # Syntax validation
      - id: check-yaml
        args: [--unsafe]  # allow !include etc.
      - id: check-toml
      - id: check-json
      - id: check-merge-conflict
      - id: check-case-conflict
      - id: check-symlinks

      # Security
      - id: detect-private-key
      - id: detect-aws-credentials
      - id: detect-azure-credentials
      - id: detect-gcp-credentials

      # Repository hygiene
      - id: forbid-new-submodules
      - id: check-added-large-files
        args: [--maxkb=500]
      - id: no-commit-to-branch
        args: [--branch, main, --branch, master, --pattern, release/*]

      # Debug detection
      - id: debug-logger
        # Catches: console.log, debugger, print(), binding.pry, etc.
```

## Quick Local Commands

```bash
# Run all generic hooks manually
pre-commit run trailing-whitespace end-of-file-fixer check-yaml check-toml check-json check-merge-conflict detect-private-key detect-aws-credentials --all-files

# Or use the pre-commit-hooks directly
# Trailing whitespace
sed -i 's/[[:space:]]*$//' $(find . -type f -not -path "./.git/*")

# End of file newline
find . -type f -not -path "./.git/*" -exec sh -c 'tail -c1 "$1" | read _ || echo >> "$1"' _ {} \;

# Check for merge conflicts
grep -r "<<<<<<< HEAD" --exclude-dir=.git .
```

## Editor Integration

### VS Code (`settings.json`)

```json
{
  "files.trimTrailingWhitespace": true,
  "files.insertFinalNewline": true,
  "files.trimFinalNewlines": true,
  "files.eol": "\n",
  "[yaml]": {
    "editor.defaultFormatter": "redhat.vscode-yaml"
  },
  "[json]": {
    "editor.defaultFormatter": "vscode.json-language-features"
  },
  "[toml]": {
    "editor.defaultFormatter": "tamasfe.even-better-toml"
  }
}
```

### Neovim (lazy.nvim)

```lua
{
  "stevearc/conform.nvim",
  opts = {
    formatters_by_ft = {
      yaml = { "prettier" },
      json = { "prettier" },
      toml = { "taplo" },
      markdown = { "prettier" },
    },
  },
},
{
  "mfussenegger/nvim-lint",
  opts = {
    linters_by_ft = {
      yaml = { "yamllint" },
      json = { "jsonlint" },
      markdown = { "markdownlint" },
    },
  },
}
```

## CI Pipeline (GitHub Actions)

```yaml
# .github/workflows/generic.yml
name: Generic Checks
on: [push, pull_request]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - uses: pre-commit/action@v3.0.0
        with:
          extra_args: --all-files --hook-stage=push
```

## File-Specific Checks

### Markdown

```yaml
# Add to .pre-commit-config.yaml
- repo: https://github.com/igorshubovych/markdownlint-cli
  rev: v0.41.0
  hooks:
    - id: markdownlint
      args: [--fix, --config, .markdownlint.json]
```

```json
// .markdownlint.json
{
  "MD013": false,  // line length
  "MD033": false,  // inline HTML
  "MD041": false,  // first line heading
  "default": true
}
```

### Dockerfile

```yaml
- repo: https://github.com/hadolint/hadolint
  rev: v2.12.0
  hooks:
    - id: hadolint
      args: [--ignore, DL3008, --ignore, DL3009]  # pin versions, allow apt-get update
```

### GitHub Actions

```yaml
- repo: https://github.com/rhysd/actionlint
  rev: v1.6.27
  hooks:
    - id: actionlint
```

### TOML (taplo)

```yaml
- repo: https://github.com/tamasfe/taplo
  rev: 0.9.0
  hooks:
    - id: taplo
      args: [--check]  # or remove for auto-format
```

## Secrets Detection (Advanced)

```yaml
# Add for comprehensive secret scanning
- repo: https://github.com/trufflesecurity/trufflehog
  rev: v3.70.0
  hooks:
    - id: trufflehog
      args: [--no-fail, --json]  # --no-fail for pre-commit, fail in CI
```

```yaml
# CI only - fail on secrets
# .github/workflows/secrets.yml
- uses: trufflesecurity/trufflehog@main
  with:
    path: ./
    base: main
    head: HEAD
    extra_args: --fail --json
```

## License Headers

```yaml
- repo: https://github.com/pre-commit/pre-commit-hooks
  rev: v4.6.0
  hooks:
    - id: check-license-header
      args: [--license-header-file, .license-header.txt]
```

```
# .license-header.txt
Copyright (c) {{YEAR}} {{AUTHOR}}. All rights reserved.
Licensed under the MIT License.
```

## Performance Notes

- Generic hooks: ~0.5-2s total
- Run all in pre-commit (they're fast)
- Heavy checks (trufflehog, hadolint) → `pre-push` or CI