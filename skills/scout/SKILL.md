---
name: scout
description: Explore codebases with semantic search. Use when exploring unfamiliar code, finding implementations by concept or behavior, tracing feature logic, or locating relevant source files. Automatically creates missing repository embeddings before searching.
---

# `scout`

Explore source code semantically using natural-language queries. Backed by `google/embeddinggemma-2` embeddings on local vLLM (`http://localhost:8000`) and SQLite vector stores (`~/.cache/code-embed/<repo-hash>.db`).

If the repository does not have embeddings yet, Scout generates them automatically on the first search run.

## Prerequisites

- `uv` installed and available on `PATH`.
- Local vLLM server running on `http://localhost:8000` (or `CODE_EMBED_URL` set).
- If the server is stopped, start it from the `embedding-gemma-2` directory:
  `docker compose up -d` (or `systemctl --user start vllm-embeddinggemma2.service`).

## Workflow

### 1. Run Semantic Search

Execute a search query against the target repository root:

```bash
uv run skills/scout/scripts/scout.py search "how is user authentication verified?" --root . --top-k 5
```

> Shorthand query syntax also works:
> ```bash
> uv run skills/scout/scripts/scout.py "how is user authentication verified?" --root .
> ```
> When invoking from another repository, replace `skills/scout/scripts/scout.py` with the absolute path to this script.

### 2. Auto-Embedding Behavior

If vector embeddings do not exist for the target repository, Scout automatically indexes all tracked and non-ignored text files before evaluating the query:
1. Detects missing or empty SQLite database for `--root`.
2. Emits progress status to `stderr`: `[scout] No embeddings found for <path>. Generating embeddings...`.
3. Indexes repository files with the local vLLM embedding server.
4. Returns the top-k matching results with `"auto_indexed": true`.

To synchronize updated files before searching on an already-indexed repository, pass `--sync`:

```bash
uv run skills/scout/scripts/scout.py search "payment webhook handler" --root . --sync
```

### 3. Inspect Results and Read Source

Scout writes JSON results to `stdout`:

```json
{
  "query": "how is user authentication verified?",
  "results": [
    {
      "path": "src/auth/service.py",
      "start_line": 42,
      "end_line": 85,
      "score": 0.841203,
      "text": "def verify_token(token: str) -> User:\n    ..."
    }
  ]
}
```

Use the returned `path`, `start_line`, and `end_line` to read the exact source sections with your file-reading tools.

## Reference

### Inspect Status

To check index presence and chunk counts without running a search query:

```bash
uv run skills/scout/scripts/scout.py status --root .
```

### Advanced Index Management

To rebuild embeddings from scratch, tune batch sizes, or clear repository databases, use the [`code-embed`](../code-embed/SKILL.md) skill:

```bash
uv run skills/code-embed/scripts/code_embed.py index --root . --rebuild
uv run skills/code-embed/scripts/code_embed.py clear --root .
```

### Environment Variables

- `CODE_EMBED_URL`: vLLM base URL (default `http://localhost:8000`).
- `CODE_EMBED_CACHE_DIR`: SQLite vector database directory (default `~/.cache/code-embed`).
