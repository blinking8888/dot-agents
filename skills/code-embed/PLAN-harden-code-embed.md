# Plan: Harden `code-embed` Against Indexing Failures

## 1. Goal

Harden `code-embed` so `index` runs complete reliably on real repositories without failing on generated assets, giant files, or vLLM token-limit errors. This keeps agents from falling back to reading repository files or debugging the skill script during normal indexing.

## 2. Approach

Make four targeted improvements to [code_embed.py](file:///home/s2r/.gemini/skills/code-embed/scripts/code_embed.py) and add a `pytest` suite:

1. **Default artifact filtering + `.embedignore`:** Expand `SKIP_DIRS` (add `dist`, `build`, `.next`, `target`, `coverage`) and `SKIP_PATTERNS` (add glob patterns `*.min.js`, `*.min.css`, `*.map`, `*.bundle.js`). Load optional `.embedignore` rules from the repository root using `fnmatch`-style matching. This prevents generated or bundled assets from entering the embedding queue.
2. **Maximum file size guard (512 KiB):** Skip files larger than `MAX_FILE_BYTES = 524288` during discovery. Report skipped large files in the `index` JSON output (`skipped_large_files`). This avoids spending minutes embedding SQL dumps or large JSON fixtures.
3. **Batch bisection and adaptive truncation on HTTP 400:** When `embed_texts` receives an HTTP 400 context-length error for a batch, bisect the batch recursively down to single chunks. For a single offending chunk, shrink its text by half repeatedly (down to `MIN_CHUNK_CHARS = 256`) until vLLM accepts it, or skip it and record it in `skipped_chunks`. This prevents one dense chunk from aborting the entire repository index.
4. **Incremental per-file SQLite persistence:** Flush and commit each file's chunks and SHA-256 hash to SQLite as soon as its chunks are embedded, instead of buffering all vectors in memory until the end. If a run is interrupted, the next `index` run skips already-committed files.

## 3. Block diagram

```mermaid
flowchart TD
    CLI["CLI: code_embed.py index"] --> Discover["discover_files()"]
    Discover --> Filters["Filter: SKIP_DIRS, SKIP_PATTERNS, .embedignore, MAX_FILE_BYTES"]
    Filters --> TextCheck["is_text_file() & SHA-256 diff"]
    TextCheck --> Chunk["chunk_text()"]
    Chunk --> Embed["embed_batch_resilient()"]
    Embed --> VLLM["vLLM /v1/embeddings"]
    VLLM -- "HTTP 200" --> Persist["SQLite per-file commit (files + chunks)"]
    VLLM -- "HTTP 400 (batch > 1)" --> Bisect["Split batch in half and retry"]
    Bisect --> Embed
    VLLM -- "HTTP 400 (batch == 1)" --> Shrink["Halve chunk text (>= 256 chars) or skip"]
    Shrink --> Embed
    Persist --> Summary["JSON stdout summary"]
```

## 4. Sequences

### Indexing with resilient batch embedding and per-file commit

```mermaid
sequenceDiagram
    participant Agent
    participant CLI as code_embed.py
    participant FS as Repository FS
    participant VLLM as vLLM Server
    participant DB as SQLite Cache

    Agent->>CLI: index --root .
    CLI->>FS: git ls-files / os.walk + .embedignore + size check
    FS-->>CLI: filtered file list + skipped_large_files
    CLI->>DB: read stored file SHA-256 hashes
    loop For each changed file
        CLI->>CLI: chunk_text() + format_document_prompt()
        CLI->>VLLM: POST /v1/embeddings (batch)
        alt HTTP 200
            VLLM-->>CLI: float32 vectors
        else HTTP 400 context length (batch > 1)
            CLI->>VLLM: bisect batch recursively
        else HTTP 400 context length (single chunk)
            CLI->>CLI: halve text down to 256 chars or mark skipped
        end
        CLI->>DB: BEGIN -> replace file chunks & hash -> COMMIT
    end
    CLI-->>Agent: JSON summary (indexed, skipped, skipped_large_files, skipped_chunks)
```

## 5. Contracts

### `index_repo` JSON output (`stdout`)

Adds two diagnostic fields while preserving existing keys:

```json
{
  "root": "/abs/path/to/repo",
  "db": "/home/user/.cache/code-embed/<hash>.db",
  "indexed_files": 12,
  "skipped_files": 40,
  "removed_files": 0,
  "skipped_large_files": ["data/dump.sql"],
  "skipped_chunks": [
    {"path": "src/dense.txt", "start_line": 1, "end_line": 120, "reason": "context_length_exceeded"}
  ],
  "total_chunks": 185
}
```

### `.embedignore` file format

- Location: `<repo_root>/.embedignore` (optional).
- Syntax: UTF-8 text, one pattern per line. Blank lines and lines starting with `#` are ignored.
- Matching: Matches relative POSIX path or basename using `fnmatch` (e.g., `*.generated.ts`, `fixtures/*`).

### Constants and helper signatures in `code_embed.py`

- `MAX_FILE_BYTES = 524_288` (512 KiB).
- `MIN_CHUNK_CHARS = 256`.
- `load_embedignore(root: Path) -> list[str]`
- `is_ignored_path(rel_path: Path, ignore_patterns: list[str]) -> bool`
- `embed_prompts_resilient(items: list[tuple[str, Chunk, str]], batch_size: int, base_url: str | None = None) -> tuple[list[tuple[str, Chunk, np.ndarray]], list[dict[str, Any]]]`

## 6. Code

- Existing implementation to extend: [code_embed.py](file:///home/s2r/.gemini/skills/code-embed/scripts/code_embed.py)
  - Reuse `SKIP_DIRS`, `SKIP_PATTERNS`, `_git_discover_files`, `_walk_discover_files`, `discover_files`, `embed_texts`, `index_repo`.
- Skill documentation to update: [SKILL.md](file:///home/s2r/.gemini/skills/code-embed/SKILL.md) (document `.embedignore`, 512 KiB file cap, and new JSON output fields).
- New test file to create: `/home/s2r/.gemini/skills/code-embed/tests/test_code_embed.py`.

## 7. Behaviors

### Feature 1: File Filtering and `.embedignore`

- **FILT-A1 (Acceptance):** Given a repository containing `dist/app.js`, `vendor/lib.min.js`, and `app.js.map`, when `index` runs, then `code_embed.py` skips those files and indexes only source files.
- **FILT-A2 (Acceptance):** Given a repository with `.embedignore` containing `fixtures/*`, when `index` runs, then `code_embed.py` skips all files under `fixtures/`.
- **FILT-A3 (Acceptance):** Given a repository with a 600 KiB text file `big.sql`, when `index` runs, then `code_embed.py` skips `big.sql` and lists `"big.sql"` in `skipped_large_files`.
- **FILT-U1 (Unit):** Given a `.embedignore` with comments (`#`), blank lines, and glob patterns, when `load_embedignore` parses it, then it returns only active patterns.
- **FILT-U2 (Unit):** Given `MAX_FILE_BYTES` of 512 KiB, when a file is exactly 524,288 bytes, then discovery includes it; when a file is 524,289 bytes, then discovery skips it.

### Feature 2: Resilient Batch Embedding

- **EMB-A1 (Acceptance):** Given a batch of chunks where one chunk exceeds vLLM's token limit and triggers HTTP 400, when `index` runs, then `code_embed.py` embeds all valid chunks without aborting.
- **EMB-U1 (Unit):** Given a batch of 4 items where item 3 triggers HTTP 400, when `embed_prompts_resilient` runs, then it bisects the batch, embeds items 1, 2, and 4 at full length, and shrinks item 3.
- **EMB-U2 (Unit):** Given a single chunk that still triggers HTTP 400 at `MIN_CHUNK_CHARS` (256), when `embed_prompts_resilient` runs, then it skips that chunk and appends an entry to `skipped_chunks`.
- **EMB-U3 (Unit):** Given a non-context-length error (e.g., HTTP 500 or connection failure), when `embed_prompts_resilient` runs, then it raises `VLLMError` immediately without bisecting.

### Feature 3: Incremental Per-File Persistence

- **PERS-A1 (Acceptance):** Given a repository of 3 files where file 3 fails with `VLLMError` (server down), when `index` runs again after the server recovers, then files 1 and 2 are skipped as unchanged (`skipped_files == 2`).
- **PERS-U1 (Unit):** Given `rebuild=True`, when `index_repo` starts, then it clears existing `chunks` and `files` tables before processing the first file.

## 8. Open items

None. All design decisions are resolved.
