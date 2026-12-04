# Rust Pre-Commit Checks

## Core Tools

| Tool | Purpose | Install |
|------|---------|---------|
| `cargo fmt` | Format code | `rustup component add rustfmt` |
| `cargo clippy` | Lint | `rustup component add clippy` |
| `cargo check` | Type-check (fast) | Built-in |
| `cargo test` | Run tests | Built-in |
| `cargo audit` | Security audit | `cargo install cargo-audit` |
| `cargo deny` | License/bans/duplicates | `cargo install cargo-deny` |

## Recommended Pre-Commit Hooks

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/rust-lang/rustfmt
    rev: v1.7.0
    hooks:
      - id: rustfmt
        args: [--check]
        # or: args: []  # to auto-fix

  - repo: https://github.com/doublify/pre-commit-rust
    rev: v1.0.0
    hooks:
      - id: clippy
        args: [-D, warnings]  # deny warnings
        # args: []  # allow warnings

  - repo: https://github.com/EmbarkStudios/cargo-deny
    rev: 0.14.7
    hooks:
      - id: cargo-deny
        args: [check, advisories, licenses, sources]
        # Requires deny.toml config
```

## cargo deny Config (`deny.toml`)

```toml
[advisories]
# Vulnerability database: https://rustsec.org/
db = "https://github.com/RustSec/advisory-db.git"
db-path = "~/.cargo/advisory-db"
yanked = "warn"

[licenses]
allow = ["MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC", "Unicode-DFS-2016"]
deny = ["GPL-3.0-only", "AGPL-3.0-only"]
copyleft = "warn"

[bans]
multiple-versions = "warn"
highlight = "all"

[sources]
allow-registry = ["https://github.com/rust-lang/crates.io-index"]
allow-git = true
```

## Quick Local Commands

```bash
# Format check
cargo fmt --check

# Auto-format
cargo fmt

# Lint (deny warnings)
cargo clippy -- -D warnings

# Type-check only (fast)
cargo check

# Full test suite
cargo test

# Security audit
cargo audit

# All checks (CI)
cargo fmt --check && cargo clippy -- -D warnings && cargo test && cargo audit
```

## Editor Integration

### VS Code (`settings.json`)

```json
{
  "rust-analyzer.checkOnSave.command": "clippy",
  "editor.formatOnSave": true,
  "[rust]": {
    "editor.defaultFormatter": "rust-lang.rust-analyzer"
  }
}
```

### Neovim (lazy.nvim)

```lua
{
  "mrcjkb/rustaceanvim",
  ft = { "rust" },
  opts = {
    tools = { float_win_config = { border = "rounded" } },
    server = {
      default_settings = {
        ["rust-analyzer"] = {
          checkOnSave = { command = "clippy" },
          cargo = { allFeatures = true },
        }
      }
    }
  }
}
```

## CI Pipeline (GitHub Actions)

```yaml
# .github/workflows/rust.yml
name: Rust
on: [push, pull_request]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: dtolnay/rust-toolchain@stable
        with:
          components: rustfmt, clippy
      - uses: Swatinem/rust-cache@v2
      - run: cargo fmt --check
      - run: cargo clippy -- -D warnings
      - run: cargo test
      - run: cargo audit
      - uses: EmbarkStudios/cargo-deny-action@v2
```

## Workspace Tips

```bash
# Check all workspace members
cargo fmt --check --all
cargo clippy --all-targets --all-features -- -D warnings
cargo test --all-targets --all-features

# Exclude a crate from clippy
# In crate's Cargo.toml:
# [package.metadata.clippy]
# disabled = ["module_name"]
```

## Common Clippy Lints to Enable

```toml
# In Cargo.toml or clippy.toml
[workspace.lints.clippy]
pedantic = "warn"
nursery = "warn"
cargo = "warn"
# Specific allows if needed:
# missing_docs_in_private_items = "allow"
```

## Pre-Commit Performance

- `cargo check` — ~1-3s (incremental)
- `cargo fmt --check` — ~1s
- `cargo clippy` — ~5-15s (first run), ~2-5s (incremental)
- Run `clippy` in pre-commit, `test` + `audit` in `pre-push` or CI