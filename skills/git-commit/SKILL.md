---
description: |
  Steers agents to create thematic, conventional commits instead of single-blob commits.
  Triggers: "commit", "git commit", "staging changes", "preparing commit", "commit message", "install git hooks", "pre-commit hooks".
  Branches:
    - commit-guidance: how to structure commits, write messages, split changes
    - hooks-install: install and configure pre-commit hooks per project language
    - language-tools: reference for lint/format/test commands per language
---

# git-commit Skill

## Commit Guidance

### Core Principle: Thematic Commits

**Never** dump all staged changes into one commit. Each commit is a **tracer bullet** — a single logical step the reviewer can understand, revert, or cherry-pick in isolation.

### Splitting Changes

Before committing, run:

```bash
git diff --cached --stat
git diff --cached
```

Group staged changes by **theme** (not by file):

| Theme | Example |
|-------|---------|
| feat | New user-facing behaviour |
| fix | Bug repair |
| refactor | Internal restructuring, no behaviour change |
| docs | Documentation only |
| test | Adding/updating tests |
| chore | Build, deps, tooling, CI |
| style | Whitespace, formatting, no logic change |
| perf | Performance improvement |
| ci | CI/CD changes |

If a theme touches >1 file, that's fine. If one file serves >1 theme, **split the hunk** (`git add -p`).

### Commit Message Format

Follow **Conventional Commits** (see `references/conventional-commits.md`):

```
<type>(<scope>): <subject>

<body>

<footer>
```

**Subject line**: imperative, ≤72 chars, no period.  
**Body**: the **why** — not the what (the diff shows that). Include:
- Design decisions and trade-offs
- Links to specs, issues, ADRs, RFCs
- Constraints that shaped the approach
- Alternatives considered and rejected

**Footer**: `Closes #123`, `Refs: #456`, `Co-authored-by: ...`, `Breaking Change: ...`

### Example

```text
feat(auth): add passwordless login via magic links

Magic links reduce friction for new users and avoid password storage risk.
Decision: 15-min expiry, single-use tokens stored hashed (bcrypt).
Alternative considered: OAuth — deferred to Phase 2 (see ADR-004).
Spec: docs/specs/auth-magic-links.md

Closes #89
Refs: ADR-004
```

### Pre-Commit Checklist

Run before every commit:
1. `git diff --cached` — verify only intended changes staged
2. Language-specific checks (see `references/languages/`)
3. `git commit -v` — review diff in editor

---

## Hooks Installation

Use the **hooks-install** branch when the user asks to set up pre-commit hooks.

### Quick Start

```bash
# Install pre-commit framework
pipx install pre-commit  # or: brew install pre-commit / cargo install pre-commit

# Generate starter config
pre-commit sample-config > .pre-commit-config.yaml
```

### Language-Specific Hooks

See `references/languages/<language>.md` for recommended hooks per language.
Run `pre-commit autoupdate` periodically.

### Install in Repo

```bash
pre-commit install
pre-commit install --hook-type commit-msg  # for conventional commit linting
```

### Run Manually

```bash
pre-commit run --all-files
```

---

## Language Tools Reference

Progressive disclosure: each language has its own reference file in `references/languages/`.

| Language | File | Tools Covered |
|----------|------|---------------|
| Rust | `rust.md` | cargo fmt, cargo clippy, cargo test, cargo check |
| Python | `python.md` | ruff, mypy, pytest |
| JavaScript/TypeScript | `javascript.md` | eslint, prettier, tsc, vitest/jest |
| Go | `go.md` | gofmt, go vet, staticcheck, go test |
| Shell | `shell.md` | shellcheck, shfmt |
| Generic | `generic.md` | trailing whitespace, EOF newline, merge conflicts |

When working in a repo, **read the relevant language file** to know which checks to run before committing.