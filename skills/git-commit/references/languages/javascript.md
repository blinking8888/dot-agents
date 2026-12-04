# JavaScript / TypeScript Pre-Commit Checks

## Core Tools

| Tool | Purpose | Install |
|------|---------|---------|
| `eslint` | Lint JS/TS | `npm install -D eslint` |
| `prettier` | Format | `npm install -D prettier` |
| `typescript` / `tsc` | Type-check | `npm install -D typescript` |
| `vitest` / `jest` | Test | `npm install -D vitest` |
| `npm audit` / `pnpm audit` | Dependency audit | Built-in |
| `knip` | Unused exports/deps | `npm install -D knip` |
| `oxlint` | Fast linter (optional) | `npm install -D oxlint` |

## Recommended Pre-Commit Hooks

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/pre-commit/mirrors-eslint
    rev: v9.0.0
    hooks:
      - id: eslint
        args: [--fix, --max-warnings=0]
        files: \.(js|jsx|ts|tsx)$
        additional_dependencies:
          - eslint@9
          - "@eslint/js"
          - typescript-eslint
          - eslint-plugin-import
          - eslint-plugin-jsx-a11y
          - eslint-plugin-react
          - eslint-plugin-react-hooks

  - repo: https://github.com/pre-commit/mirrors-prettier
    rev: v3.2.0
    hooks:
      - id: prettier
        args: [--check]  # remove --check to auto-format
        files: \.(js|jsx|ts|tsx|json|yaml|yml|md|css|html)$

  - repo: https://github.com/pre-commit/mirrors-typescript
    rev: v5.4.0
    hooks:
      - id: typescript
        args: [--noEmit]
        files: \.(ts|tsx)$
        additional_dependencies: [typescript]

  - repo: local
    hooks:
      - id: knip
        name: knip (unused code)
        entry: npx knip
        language: system
        types: [javascript, typescript]
        pass_filenames: false
```

## ESLint Config (Flat Config: `eslint.config.js`)

```js
// eslint.config.js
import js from "@eslint/js";
import tseslint from "typescript-eslint";
import pluginImport from "eslint-plugin-import";
import pluginReact from "eslint-plugin-react";
import pluginReactHooks from "eslint-plugin-react-hooks";
import pluginJsxA11y from "eslint-plugin-jsx-a11y";

export default tseslint.config(
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["**/*.{js,jsx,ts,tsx}"],
    plugins: {
      import: pluginImport,
      react: pluginReact,
      "react-hooks": pluginReactHooks,
      "jsx-a11y": pluginJsxA11y,
    },
    settings: {
      react: { version: "18.3" },
      "import/resolver": { typescript: true, node: true },
    },
    rules: {
      "react/react-in-jsx-scope": "off",
      "react/prop-types": "off",
      "import/order": ["error", { "newlines-between": "always" }],
      "no-console": ["warn", { allow: ["warn", "error"] }],
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
    },
  },
  {
    ignores: ["dist/", "build/", "node_modules/", "*.config.js", "*.config.ts"],
  }
);
```

## Prettier Config (`.prettierrc`)

```json
{
  "semi": true,
  "singleQuote": true,
  "tabWidth": 2,
  "trailingComma": "es5",
  "printWidth": 100,
  "bracketSpacing": true,
  "arrowParens": "avoid",
  "endOfLine": "lf"
}
```

## TypeScript Config (`tsconfig.json`)

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "moduleResolution": "bundler",
    "jsx": "react-jsx",
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "noImplicitOverride": true,
    "noPropertyAccessFromIndexSignature": true,
    "forceConsistentCasingInFileNames": true,
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "skipLibCheck": true,
    "baseUrl": ".",
    "paths": {
      "@/*": ["src/*"]
    }
  },
  "include": ["src", "tests", "*.config.ts"],
  "exclude": ["node_modules", "dist", "build"]
}
```

## Quick Local Commands

```bash
# Lint + auto-fix
npx eslint . --fix --max-warnings=0

# Format check
npx prettier --check .

# Auto-format
npx prettier --write .

# Type check
npx tsc --noEmit

# Run tests
npx vitest run

# Dependency audit
npm audit
# or
pnpm audit

# Unused code check
npx knip

# All checks (CI)
npx eslint . --fix --max-warnings=0 && npx prettier --check . && npx tsc --noEmit && npx vitest run && npm audit
```

## Editor Integration

### VS Code (`settings.json`)

```json
{
  "editor.formatOnSave": true,
  "editor.codeActionsOnSave": {
    "source.fixAll.eslint": "explicit",
    "source.organizeImports": "explicit"
  },
  "editor.defaultFormatter": "esbenp.prettier-vscode",
  "eslint.validate": ["javascript", "javascriptreact", "typescript", "typescriptreact"],
  "typescript.tsdk": "node_modules/typescript/lib"
}
```

### Neovim (lazy.nvim)

```lua
{
  "stevearc/conform.nvim",
  opts = {
    formatters_by_ft = {
      javascript = { "prettier", "eslint_d" },
      typescript = { "prettier", "eslint_d" },
      javascriptreact = { "prettier", "eslint_d" },
      typescriptreact = { "prettier", "eslint_d" },
      json = { "prettier" },
      yaml = { "prettier" },
      markdown = { "prettier" },
    },
  },
},
{
  "mfussenegger/nvim-lint",
  opts = {
    linters_by_ft = {
      javascript = { "eslint_d" },
      typescript = { "eslint_d" },
      javascriptreact = { "eslint_d" },
      typescriptreact = { "eslint_d" },
    },
  },
}
```

## CI Pipeline (GitHub Actions)

```yaml
# .github/workflows/js-ts.yml
name: JavaScript/TypeScript
on: [push, pull_request]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: '20'
          cache: 'npm'
      - run: npm ci
      - run: npm run lint      # eslint --fix --max-warnings=0
      - run: npm run format    # prettier --check
      - run: npm run typecheck # tsc --noEmit
      - run: npm run test      # vitest run
      - run: npm audit --audit-level=high
      - run: npx knip
```

## Package.json Scripts

```json
{
  "scripts": {
    "lint": "eslint . --fix --max-warnings=0",
    "lint:check": "eslint . --max-warnings=0",
    "format": "prettier --check .",
    "format:fix": "prettier --write .",
    "typecheck": "tsc --noEmit",
    "test": "vitest run",
    "test:watch": "vitest",
    "check": "npm run lint:check && npm run format && npm run typecheck && npm run test",
    "audit": "npm audit --audit-level=high"
  }
}
```

## Pre-Commit Performance

- `eslint --fix` — ~1-3s (use `eslint_d` daemon for speed)
- `prettier --check` — ~0.5-1s
- `tsc --noEmit` — ~2-8s (use `--incremental` + project references)
- Run `eslint` + `prettier` in pre-commit, `tsc` + `test` + `audit` in `pre-push` or CI

## Monorepo Tips

```bash
# Turbo / Nx: run only affected
npx turbo run lint typecheck test --filter=./packages/...

# Knip workspace
# knip.config.json
{
  "workspaces": {
    "packages/*": "package.json"
  },
  "entry": ["packages/*/src/index.ts"]
}
```