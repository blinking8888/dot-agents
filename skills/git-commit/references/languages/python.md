# Python Pre-Commit Checks

## Core Tools

| Tool | Purpose | Install |
|------|---------|---------|
| `ruff` | Fast lint + format (replaces flake8, black, isort, etc.) | `pipx install ruff` / `pip install ruff` |
| `mypy` | Static type checking | `pipx install mypy` / `pip install mypy` |
| `pytest` | Test runner | `pip install pytest` |
| `bandit` | Security lint | `pip install bandit` |
| `pip-audit` | Dependency vulnerability scan | `pip install pip-audit` |

## Recommended Pre-Commit Hooks

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.4.0
    hooks:
      - id: ruff
        args: [--fix, --exit-non-zero-on-fix, --show-fixes]
      - id: ruff-format
        args: [--check]  # remove --check to auto-format

  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.10.0
    hooks:
      - id: mypy
        args: [--strict, --show-error-codes]
        additional_dependencies: [types-requests, types-PyYAML]  # add stubs as needed

  - repo: https://github.com/pycqa/bandit
    rev: 1.7.7
    hooks:
      - id: bandit
        args: [-r, ., -x, tests/]  # exclude tests

  - repo: https://github.com/pypa/pip-audit
    rev: v2.7.0
    hooks:
      - id: pip-audit
        args: [--desc, on]  # show descriptions
```

## Ruff Config (`pyproject.toml`)

```toml
[tool.ruff]
target-version = "py312"
line-length = 100
select = [
    "E",   # pycodestyle
    "F",   # pyflakes
    "I",   # isort
    "UP",  # pyupgrade
    "B",   # flake8-bugbear
    "C4",  # flake8-comprehensions
    "SIM", # flake8-simplify
    "T20", # flake8-print (print statements)
    "ARG", # flake8-unused-arguments
    "PTH", # flake8-use-pathlib
    "ERA", # eradicate (commented code)
    "PL",  # pylint
    "TRY", # tryceratops
]
ignore = [
    "E501",  # line too long (handled by formatter)
    "B008",  # function calls in default args (sometimes intentional)
    "S101",  # assert (used in tests)
]
per-file-ignores = {
    "tests/**/*": ["S101", "T201", "PLR2004"],  # allow prints, magic numbers in tests
}
fixable = ["ALL"]
unfixable = ["T201", "T203"]  # print, logging

[tool.ruff.format]
quote-style = "double"
indent-style = "space"
skip-magic-trailing-comma = false
line-ending = "lf"

[tool.ruff.lint.isort]
known-first-party = ["myproject"]
```

## Mypy Config (`pyproject.toml`)

```toml
[tool.mypy]
python_version = "3.12"
strict = true
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
disallow_incomplete_defs = true
check_untyped_defs = true
no_implicit_optional = true
show_error_codes = true
pretty = true

[[tool.mypy.overrides]]
module = ["tests.*"]
ignore_missing_imports = true
```

## Quick Local Commands

```bash
# Lint + auto-fix
ruff check --fix .

# Format check
ruff format --check .

# Auto-format
ruff format .

# Type check
mypy .

# Run tests
pytest

# Security scan
bandit -r .

# Dependency audit
pip-audit --desc on

# All checks (CI)
ruff check --fix . && ruff format --check . && mypy . && pytest && bandit -r . && pip-audit
```

## Editor Integration

### VS Code (`settings.json`)

```json
{
  "python.linting.enabled": true,
  "python.linting.ruffEnabled": true,
  "python.formatting.provider": "ruff",
  "editor.formatOnSave": true,
  "editor.codeActionsOnSave": {
    "source.fixAll.ruff": "explicit",
    "source.organizeImports.ruff": "explicit"
  },
  "python.analysis.typeCheckingMode": "strict"
}
```

### Neovim (lazy.nvim)

```lua
{
  "stevearc/conform.nvim",
  opts = {
    formatters_by_ft = {
      python = { "ruff_format", "ruff_fix" },
    },
  },
},
{
  "mfussenegger/nvim-lint",
  opts = {
    linters_by_ft = {
      python = { "ruff", "mypy" },
    },
  },
}
```

## CI Pipeline (GitHub Actions)

```yaml
# .github/workflows/python.yml
name: Python
on: [push, pull_request]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - uses: astral-sh/setup-ruff@v3
      - run: ruff check --fix .
      - run: ruff format --check .
      - run: pip install mypy pytest bandit pip-audit
      - run: mypy .
      - run: pytest
      - run: bandit -r .
      - run: pip-audit --desc on
```

## Pre-Commit Performance

- `ruff check --fix` — ~0.1-0.5s (very fast)
- `ruff format --check` — ~0.1-0.3s
- `mypy` — ~2-10s (use daemon: `mypy --daemon`)
- Run `ruff` in pre-commit, `mypy` + `pytest` + `bandit` + `pip-audit` in `pre-push` or CI

## Project Structure Tips

```
myproject/
├── pyproject.toml      # ruff, mypy, pytest, bandit config
├── src/
│   └── myproject/
├── tests/
│   └── test_*.py
├── .pre-commit-config.yaml
└── uv.lock / requirements.txt
```

Use `uv` for faster installs: `uv pip install -r requirements.txt`