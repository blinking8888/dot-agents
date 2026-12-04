# Conventional Commits Reference

## Specification

Full spec: https://www.conventionalcommits.org/en/v1.0.0/

## Type Enum

| Type | Purpose | SemVer Impact |
|------|---------|---------------|
| `feat` | New feature | MINOR |
| `fix` | Bug fix | PATCH |
| `refactor` | Code restructuring, no behaviour change | — |
| `docs` | Documentation only | — |
| `test` | Adding/updating tests | — |
| `chore` | Build, deps, tooling, CI | — |
| `style` | Formatting, whitespace, no logic change | — |
| `perf` | Performance improvement | PATCH |
| `ci` | CI/CD changes | — |
| `build` | Build system, external deps | — |
| `revert` | Reverts a previous commit | — |

## Scope

Optional. Names the module, component, or area affected: `auth`, `api`, `ui`, `db`, `config`, `docker`, etc.

Use lowercase, hyphenated: `user-profile`, `payment-gateway`.

## Subject Line

- Imperative mood: "add", not "adds" or "added"
- Lowercase first letter
- No trailing period
- ≤72 characters (hard limit 50 for GitHub UI)

## Body

Wrap at 72 chars. Explain **why**, not **what**.

Include:
- Problem context
- Solution rationale
- Trade-offs
- Links: issues, PRs, ADRs, specs, docs
- Constraints (platform, compat, performance)
- Alternatives considered

## Footer

Optional. One token per line:

```
Closes #123
Fixes #456
Refs: #789
Co-authored-by: Name <email@example.com>
Breaking Change: <description>
```

## Breaking Changes

Two ways to signal:

1. `!` after type/scope: `feat(api)!: drop v1 endpoints`
2. `Breaking Change:` footer (preferred for clarity)

Both trigger MAJOR version bump in semantic-release tooling.

## Examples

### Feature with scope and body

```
feat(billing): add proration for mid-cycle plan changes

Customers upgrading/downgrading mid-cycle now receive prorated credits.
Calculation uses daily rate based on current plan price.
Edge case: downgrades on last day of cycle — credit full day (see #234).

Closes #198
Refs: ADR-012 (billing model)
```

### Fix with breaking change footer

```
fix(security): validate JWT audience claim

Prevents token confusion attacks across services.
Added `aud` claim verification in middleware.
Default audience = service name from config.

Breaking Change: services must now include aud claim in issued tokens.
Migration: deploy all services together or enable compat mode (env JWT_COMPAT=1).
```

### Chore with co-author

```
chore(deps): upgrade tokio to 1.38

Performance improvements in IO driver.
Required updating async-trait to 0.1.76 for compatibility.

Co-authored-by: Renovate Bot <bot@renovateapp.com>
```

### Revert

```
revert: "feat(ui): add dark mode toggle"

This reverts commit abc1234.
Dark mode causes layout shift on Safari 16 (see #567).
Will re-implement with CSS prefers-color-scheme media query.
```

## Tooling

| Tool | Purpose |
|------|---------|
| `commitlint` | Lint commit messages |
| `commitizen` | Interactive commit wizard |
| `semantic-release` | Automated versioning from commits |
| `conventional-changelog` | Generate CHANGELOG.md |
| `gitmoji` | Emoji prefixes (alternative style) |

## Commit Message Linting (commitlint)

Install:

```bash
npm install --save-dev @commitlint/{cli,config-conventional}
echo "export default { extends: ['@commitlint/config-conventional'] }" > commitlint.config.js
```

Hook via husky or pre-commit:

```yaml
# .pre-commit-config.yaml
- repo: https://github.com/commitlint/commitlint
  rev: v19.0.0
  hooks:
    - id: commitlint
      stages: [commit-msg]
      additional_dependencies: ['@commitlint/config-conventional']
```