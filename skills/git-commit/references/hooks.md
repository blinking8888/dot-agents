# Git Hooks Reference

## Hook Types

| Hook | Trigger | Use Case |
|------|---------|----------|
| `pre-commit` | Before commit created | Lint, format, test, secret scan |
| `prepare-commit-msg` | Before commit message editor opens | Auto-generate message template |
| `commit-msg` | After message edited, before commit | Lint commit message (conventional commits) |
| `post-commit` | After commit created | Notifications, triggers |
| `pre-push` | Before push to remote | Full test suite, security scan |
| `pre-rebase` | Before rebase | Prevent rebasing published branches |

## pre-commit Framework

**Recommended**: Use [pre-commit](https://pre-commit.com/) — manages hooks across languages, versions, and installs.

### Install

```bash
# macOS
brew install pre-commit

# Linux (pipx)
pipx install pre-commit

# Cargo
cargo install pre-commit

# Arch
pacman -S pre-commit
```

### Config: `.pre-commit-config.yaml`

```yaml
repos:
  # Generic checks
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-toml
      - id: check-json
      - id: check-merge-conflict
      - id: detect-private-key
      - id: detect-aws-credentials
      - id: forbid-new-submodules

  # Commit message linting
  - repo: https://github.com/commitlint/commitlint
    rev: v19.0.0
    hooks:
      - id: commitlint
        stages: [commit-msg]
        additional_dependencies: ['@commitlint/config-conventional']

  # Language-specific (see language files for more)
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.4.0
    hooks:
      - id: ruff
        args: [--fix, --exit-non-zero-on-fix]
      - id: ruff-format

  - repo: https://github.com/rust-lang/rustfmt
    rev: v1.7.0
    hooks:
      - id: rustfmt
        args: [--check]

  - repo: https://github.com/doublify/pre-commit-rust
    rev: v1.0.0
    hooks:
      - id: clippy
        args: [-D, warnings]
```

### Commands

```bash
# Install hooks in .git/hooks/
pre-commit install
pre-commit install --hook-type commit-msg

# Run on all files (CI)
pre-commit run --all-files

# Run specific hook
pre-commit run ruff --all-files

# Update hook versions
pre-commit autoupdate

# Uninstall
pre-commit uninstall
```

### Skip Hooks (Emergency Only)

```bash
git commit --no-verify
# or
SKIP=ruff git commit
```

**Never** skip in CI.

## Manual Hooks (No Framework)

Place scripts in `.git/hooks/<hook-name>` (executable).

### Example: pre-commit

```bash
#!/bin/sh
# .git/hooks/pre-commit

# Run cargo fmt check
if command -v cargo >/dev/null 2>&1; then
  cargo fmt --check || exit 1
fi

# Run ruff
if command -v ruff >/dev/null 2>&1; then
  ruff check --fix . || exit 1
fi

exit 0
```

### Example: commit-msg

```bash
#!/bin/sh
# .git/hooks/commit-msg

# Validate conventional commit format
commit_msg=$(cat "$1")
pattern='^(feat|fix|refactor|docs|test|chore|style|perf|ci|build|revert)(\(.+\))?: .{1,72}'

if ! echo "$commit_msg" | head -1 | grep -qE "$pattern"; then
  echo "Invalid commit message format. Use conventional commits."
  exit 1
fi
```

## CI Integration

```yaml
# .github/workflows/pre-commit.yaml
name: Pre-commit
on: [push, pull_request]
jobs:
  pre-commit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - uses: pre-commit/action@v3.0.0
```

## Best Practices

1. **Fast feedback**: Hooks should complete in <10s. Heavy tests → `pre-push` or CI.
2. **Auto-fix**: Prefer tools that `--fix` (ruff, prettier, cargo fmt) so devs don't fight the hook.
3. **Version pinning**: Pin `rev` in `.pre-commit-config.yaml`; run `pre-commit autoupdate` monthly.
4. **Local overrides**: Use `.pre-commit-config.yaml.local` (gitignored) for machine-specific hooks.
5. **Document**: Add hook setup to `CONTRIBUTING.md` or `README.md`.