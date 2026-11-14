---
name: code-embed
description: Index source code into local SQLite vector embeddings using vLLM EmbeddingGemma 2. Use when indexing repositories, updating changed embeddings, checking server or index status, or clearing embedding caches.
---

# `code-embed`

Generate and manage local vector embeddings for source repositories. Backed by `google/embeddinggemma-2` on local vLLM (`http://localhost:8000`) and SQLite (`~/.cache/code-embed/<repo-hash>.db`).

> For semantic code search and codebase exploration, use the companion skill [`scout`](../scout/SKILL.md).

## Prerequisites

- `uv` installed and available on `PATH`.
- Local vLLM server running on `http://localhost:8000` (or `CODE_EMBED_URL` set).
- If the server is stopped, start it from the `embedding-gemma-2` directory:
  `docker compose up -d` (or `systemctl --user start vllm-embeddinggemma2.service`).

## Commands

All commands output JSON to `stdout` and write diagnostics to `stderr` on failure.

> When invoking from another repository, replace `skills/code-embed/scripts/code_embed.py` with the absolute path to this script and pass `--root /path/to/repo`.

### 1. Check Server and Index Status

Inspect vLLM endpoint health and current repository chunk counts.

```bash
uv run skills/code-embed/scripts/code_embed.py status --root .
```

### 2. Index or Incrementally Update a Repository

Index tracked and non-ignored text files. Unchanged files are skipped by SHA-256 hash. Removed files are purged from the database.

```bash
uv run skills/code-embed/scripts/code_embed.py index --root .
```

Options:
- `--batch-size N`: embeddings per HTTP request (default `32`).
- `--rebuild`: drop and rebuild all chunks from scratch.

### 3. Clear Repository Index

Delete the SQLite vector database for the repository.

```bash
uv run skills/code-embed/scripts/code_embed.py clear --root .
```

## Environment Variables

- `CODE_EMBED_URL`: vLLM base URL (default `http://localhost:8000`).
- `CODE_EMBED_CACHE_DIR`: SQLite index directory (default `~/.cache/code-embed`).

