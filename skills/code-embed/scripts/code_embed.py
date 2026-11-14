#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "numpy>=1.26",
# ]
# ///
"""Local semantic code search CLI backed by vLLM and SQLite."""

from __future__ import annotations

import argparse
import codecs
import fnmatch
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_CHUNK_SIZE = 120
DEFAULT_OVERLAP = 20
BINARY_SNIFF_BYTES = 8192
SKIP_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    "dist",
    "build",
    ".next",
    "target",
    "coverage",
}
# Lockfiles and minified/generated files that are non-source or exceed context length limits
SKIP_PATTERNS = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Cargo.lock",
    "poetry.lock",
    "Pipfile.lock",
    "composer.lock",
    "bun.lockb",
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.bundle.js",
    ".embedignore",
}
MAX_FILE_BYTES = 524_288
MAX_CHUNK_CHARS = 4000
MIN_CHUNK_CHARS = 256

DEFAULT_URL = "http://localhost:8000"
DEFAULT_MODEL = "google/embeddinggemma-2"
DEFAULT_BATCH_SIZE = 32
DEFAULT_TOP_K = 5
HTTP_TIMEOUT_SECONDS = 120


class VLLMError(RuntimeError):
    """Raised when the vLLM embedding endpoint is unreachable or returns an error."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class Chunk:
    """A contiguous 1-based line-range chunk of a source file."""

    start_line: int
    end_line: int
    text: str


def get_vllm_base_url() -> str:
    """Return the configured vLLM base URL from CODE_EMBED_URL or default."""
    raw = os.environ.get("CODE_EMBED_URL", DEFAULT_URL).strip()
    if not raw:
        return DEFAULT_URL
    if "://" not in raw:
        raw = f"http://{raw}"
    raw = raw.removesuffix("/v1/embeddings")
    return raw.rstrip("/") or DEFAULT_URL


def get_cache_dir() -> Path:
    """Return the SQLite index cache directory."""
    override = os.environ.get("CODE_EMBED_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cache" / "code-embed"


def db_path_for_root(root: Path, cache_dir: Path | None = None) -> Path:
    """Compute the deterministic <repo-hash>.db path for a repository root."""
    resolved = root.resolve()
    digest = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:16]
    target_dir = cache_dir if cache_dir is not None else get_cache_dir()
    return target_dir / f"{digest}.db"


def is_text_file(path: Path) -> bool:
    """Sniff the first 8 KiB of a file to check if it is UTF-8 text without NUL bytes."""
    try:
        with path.open("rb") as f:
            sample = f.read(BINARY_SNIFF_BYTES)
    except OSError:
        return False
    if b"\x00" in sample:
        return False
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        decoder.decode(sample, final=len(sample) < BINARY_SNIFF_BYTES)
        return True
    except UnicodeDecodeError:
        return False


def read_text_if_valid(path: Path) -> str | None:
    """Read a file as UTF-8 text, returning None for binary or unreadable files."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def chunk_text(
    content: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> list[Chunk]:
    """Split text into overlapping 1-based line-range chunks."""
    if not content.strip():
        return []
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be >= 0 and < chunk_size")

    lines = content.splitlines()
    step = chunk_size - overlap
    chunks: list[Chunk] = []

    i = 0
    while i < len(lines):
        end = min(i + chunk_size, len(lines))
        chunk_body = "\n".join(lines[i:end])
        # Safety truncate chunk if character length exceeds MAX_CHUNK_CHARS (to avoid exceeding vLLM 2048 token limit)
        if len(chunk_body) > MAX_CHUNK_CHARS:
            chunk_body = chunk_body[:MAX_CHUNK_CHARS]
        if chunk_body.strip():
            chunks.append(Chunk(start_line=i + 1, end_line=end, text=chunk_body))
        if end == len(lines):
            break
        i += step

    return chunks


def chunk_file(
    path: Path,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> list[Chunk]:
    """Read and chunk a file, returning an empty list for empty or binary files."""
    content = read_text_if_valid(path)
    if content is None:
        return []
    return chunk_text(content, chunk_size=chunk_size, overlap=overlap)


def format_document_prompt(rel_path: str | Path, text: str) -> str:
    """Format a code chunk using EmbeddingGemma 2's document prompt."""
    normalized = rel_path.as_posix() if isinstance(rel_path, Path) else rel_path.replace("\\", "/")
    return f"title: {normalized} | text: {text}"


def format_query_prompt(query: str) -> str:
    """Format a natural-language query using EmbeddingGemma 2's code retrieval prompt."""
    return f"task: code retrieval | query: {query}"


def load_embedignore(root: Path) -> list[str]:
    """Load non-empty, non-comment glob patterns from .embedignore if present."""
    ignore_file = root / ".embedignore"
    if not ignore_file.is_file():
        return []
    try:
        lines = ignore_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    patterns: list[str] = []
    for raw in lines:
        line = raw.strip()
        if line and not line.startswith("#"):
            cleaned = line.lstrip("/")
            if cleaned:
                patterns.append(cleaned)
    return patterns


def is_ignored_path(rel_path: Path, ignore_patterns: list[str]) -> bool:
    """Return True if rel_path matches SKIP_DIRS, SKIP_PATTERNS, or .embedignore rules."""
    if any(part in SKIP_DIRS for part in rel_path.parts[:-1]):
        return True
    name = rel_path.name
    if name in SKIP_PATTERNS or any(fnmatch.fnmatch(name, pat) for pat in SKIP_PATTERNS):
        return True
    rel_posix = rel_path.as_posix()
    for pat in ignore_patterns:
        if pat.endswith("/"):
            clean = pat.rstrip("/")
            if rel_posix.startswith(f"{clean}/") or fnmatch.fnmatch(rel_posix, f"*/{clean}/*"):
                return True
            continue
        if "/" not in pat and any(part == pat for part in rel_path.parts[:-1]):
            return True
        if fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat):
            return True
    return False


def _git_discover_files(root: Path) -> list[Path] | None:
    """Use git ls-files to list tracked and non-ignored untracked files."""
    try:
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode != 0 or probe.stdout.strip() != "true":
            return None
        listing = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            check=True,
        )
    except (subprocess.SubprocessError, OSError):
        return None

    paths: list[Path] = []
    for raw in listing.stdout.split(b"\x00"):
        if not raw:
            continue
        candidate = root / raw.decode("utf-8", errors="surrogateescape")
        if candidate.is_file() and not candidate.is_symlink():
            paths.append(candidate)
    return paths


def _walk_discover_files(root: Path) -> list[Path]:
    """Fallback directory walk when root is not a git repository."""
    paths: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in filenames:
            candidate = Path(dirpath, name)
            if not candidate.is_symlink() and candidate.is_file():
                paths.append(candidate)
    return paths


def _discover_files_with_skipped(root: Path) -> tuple[list[Path], list[str]]:
    """Discover non-ignored text files under root and return skipped large relative paths."""
    resolved = root.resolve()
    candidates = _git_discover_files(resolved)
    if candidates is None:
        candidates = _walk_discover_files(resolved)

    ignore_patterns = load_embedignore(resolved)
    included: list[Path] = []
    skipped_large: list[str] = []

    for path in sorted(candidates):
        rel = path.relative_to(resolved)
        if is_ignored_path(rel, ignore_patterns):
            continue
        if not is_text_file(path):
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                skipped_large.append(rel.as_posix())
                continue
        except OSError:
            continue
        included.append(path)

    return included, skipped_large


def discover_files(root: Path) -> list[Path]:
    """Discover non-ignored, non-binary text files under root."""
    included, _skipped_large = _discover_files_with_skipped(root)
    return included


def _urlopen(req: urllib.request.Request, timeout: float):
    """Open URL, bypassing HTTP_PROXY for loopback vLLM hosts."""
    host = urllib.parse.urlparse(req.full_url).hostname
    if host in {"localhost", "127.0.0.1", "::1"}:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def embed_texts(
    texts: list[str],
    base_url: str | None = None,
    model: str = DEFAULT_MODEL,
) -> list[np.ndarray]:
    """Request float32 embeddings from the vLLM OpenAI-compatible endpoint."""
    if not texts:
        return []
    url_base = (base_url or get_vllm_base_url()).rstrip("/")
    endpoint = f"{url_base}/v1/embeddings"
    payload = json.dumps({"model": model, "input": texts}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise VLLMError(
            f"vLLM endpoint {endpoint} returned HTTP {exc.code}: {detail}",
            status_code=exc.code,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise VLLMError(f"Could not reach vLLM endpoint {endpoint}: {exc}") from exc

    try:
        data = json.loads(raw)
        items = sorted(data["data"], key=lambda item: item.get("index", 0))
        vectors = [np.asarray(item["embedding"], dtype=np.float32) for item in items]
    except (KeyError, TypeError, ValueError) as exc:
        raise VLLMError(f"Invalid response from vLLM endpoint {endpoint}: {exc}") from exc

    if len(vectors) != len(texts):
        raise VLLMError(
            f"vLLM endpoint {endpoint} returned {len(vectors)} embeddings for {len(texts)} inputs"
        )
    return vectors


def _is_context_length_error(exc: VLLMError) -> bool:
    """Return True if exc represents a vLLM HTTP 400 context-length error."""
    if exc.status_code is not None and exc.status_code != 400:
        return False
    msg = str(exc).lower()
    return "context length" in msg or "max_model_len" in msg


def _embed_single_with_shrink(
    rel: str,
    chunk: Chunk,
    base_url: str | None = None,
) -> tuple[list[tuple[str, Chunk, np.ndarray]], list[dict[str, Any]]]:
    """Shrink a failing chunk by half down to MIN_CHUNK_CHARS on HTTP 400."""
    text = chunk.text
    while len(text) > MIN_CHUNK_CHARS:
        text = text[: max(MIN_CHUNK_CHARS, len(text) // 2)]
        prompt = format_document_prompt(rel, text)
        try:
            vec = embed_texts([prompt], base_url=base_url)[0]
            return [(rel, Chunk(chunk.start_line, chunk.end_line, text), vec)], []
        except VLLMError as exc:
            if not _is_context_length_error(exc):
                raise
    return [], [
        {
            "path": rel,
            "start_line": chunk.start_line,
            "end_line": chunk.end_line,
            "reason": "context_length_exceeded",
        }
    ]


def _embed_batch_recursive(
    batch: list[tuple[str, Chunk, str]],
    base_url: str | None = None,
) -> tuple[list[tuple[str, Chunk, np.ndarray]], list[dict[str, Any]]]:
    """Embed a batch, bisecting on HTTP 400 context-length errors."""
    if not batch:
        return [], []
    try:
        vecs = embed_texts([item[2] for item in batch], base_url=base_url)
        embedded = [
            (rel, chunk, vec) for (rel, chunk, _prompt), vec in zip(batch, vecs, strict=True)
        ]
        return embedded, []
    except VLLMError as exc:
        if not _is_context_length_error(exc):
            raise
        if len(batch) == 1:
            rel, chunk, _prompt = batch[0]
            return _embed_single_with_shrink(rel, chunk, base_url=base_url)
        mid = len(batch) // 2
        left_emb, left_skip = _embed_batch_recursive(batch[:mid], base_url=base_url)
        right_emb, right_skip = _embed_batch_recursive(batch[mid:], base_url=base_url)
        return left_emb + right_emb, left_skip + right_skip


def embed_prompts_resilient(
    items: list[tuple[str, Chunk, str]],
    batch_size: int = DEFAULT_BATCH_SIZE,
    base_url: str | None = None,
) -> tuple[list[tuple[str, Chunk, np.ndarray]], list[dict[str, Any]]]:
    """Embed prompt items in batches, bisecting and shrinking on HTTP 400 errors."""
    embedded: list[tuple[str, Chunk, np.ndarray]] = []
    skipped_chunks: list[dict[str, Any]] = []
    for offset in range(0, len(items), batch_size):
        batch = items[offset : offset + batch_size]
        emb, skip = _embed_batch_recursive(batch, base_url=base_url)
        embedded.extend(emb)
        skipped_chunks.extend(skip)
    return embedded, skipped_chunks


def check_vllm_health(base_url: str | None = None) -> bool:
    """Return True if the vLLM /health endpoint responds with HTTP 200."""
    url_base = (base_url or get_vllm_base_url()).rstrip("/")
    req = urllib.request.Request(f"{url_base}/health", method="GET")
    try:
        with _urlopen(req, timeout=3) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def _init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS files (
            path TEXT PRIMARY KEY,
            sha256 TEXT NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY,
            path TEXT NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            text TEXT NOT NULL,
            embedding BLOB NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_path ON chunks(path)")


def _persist_file_chunks(
    conn: sqlite3.Connection,
    rel: str,
    digest: str,
    embedded_items: list[tuple[str, Chunk, np.ndarray]],
) -> None:
    """Replace chunks and SHA-256 hash for a single file and commit."""
    conn.execute("DELETE FROM chunks WHERE path = ?", (rel,))
    conn.execute(
        "INSERT OR REPLACE INTO files (path, sha256, updated_at) VALUES (?, ?, ?)",
        (rel, digest, time.time()),
    )
    if embedded_items:
        conn.executemany(
            """
            INSERT INTO chunks (path, start_line, end_line, text, embedding)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (rel, chunk.start_line, chunk.end_line, chunk.text, vec.tobytes())
                for _item_rel, chunk, vec in embedded_items
            ],
        )
    conn.commit()


def _require_dir(root: Path) -> Path:
    resolved = root.resolve()
    if not resolved.is_dir():
        raise ValueError(f"Repository root is not an existing directory: {root}")
    return resolved


def index_repo(
    root: Path,
    batch_size: int = DEFAULT_BATCH_SIZE,
    rebuild: bool = False,
    cache_dir: Path | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Index changed files in root into the per-repo SQLite vector store."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    resolved_root = _require_dir(root)
    db_path = db_path_for_root(resolved_root, cache_dir=cache_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    discovered, skipped_large_files = _discover_files_with_skipped(resolved_root)
    current_contents: dict[str, tuple[str, str]] = {}
    for file_path in discovered:
        content = read_text_if_valid(file_path)
        if content is None:
            continue
        rel = file_path.relative_to(resolved_root).as_posix()
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        current_contents[rel] = (digest, content)

    with sqlite3.connect(db_path) as conn:
        _init_db(conn)
        stored_hashes = (
            {} if rebuild else dict(conn.execute("SELECT path, sha256 FROM files").fetchall())
        )

        removed_paths = sorted(set(stored_hashes) - set(current_contents))
        changed_files: list[tuple[str, str, list[Chunk]]] = []
        skipped_files = 0
        for rel, (digest, content) in current_contents.items():
            if stored_hashes.get(rel) == digest:
                skipped_files += 1
            else:
                changed_files.append((rel, digest, chunk_text(content)))

        if rebuild:
            conn.execute("DELETE FROM chunks")
            conn.execute("DELETE FROM files")
            conn.commit()
        elif removed_paths:
            conn.executemany("DELETE FROM chunks WHERE path = ?", [(p,) for p in removed_paths])
            conn.executemany("DELETE FROM files WHERE path = ?", [(p,) for p in removed_paths])
            conn.commit()

        skipped_chunks: list[dict[str, Any]] = []
        for rel, digest, chunks in changed_files:
            if not chunks:
                _persist_file_chunks(conn, rel, digest, [])
                continue
            file_prompts = [
                (rel, chunk, format_document_prompt(rel, chunk.text)) for chunk in chunks
            ]
            embedded_items, file_skipped = embed_prompts_resilient(
                file_prompts, batch_size=batch_size, base_url=base_url
            )
            skipped_chunks.extend(file_skipped)
            _persist_file_chunks(conn, rel, digest, embedded_items)

        total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    return {
        "root": str(resolved_root),
        "db": str(db_path),
        "indexed_files": len(changed_files),
        "skipped_files": skipped_files,
        "removed_files": len(removed_paths),
        "skipped_large_files": skipped_large_files,
        "skipped_chunks": skipped_chunks,
        "total_chunks": total_chunks,
    }


def search_repo(
    query: str,
    root: Path,
    top_k: int = DEFAULT_TOP_K,
    cache_dir: Path | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Embed query and return top-k cosine-similar chunks from the repo index."""
    if not query.strip():
        raise ValueError("query must not be empty")
    if top_k <= 0:
        raise ValueError("top_k must be positive")

    resolved_root = _require_dir(root)
    db_path = db_path_for_root(resolved_root, cache_dir=cache_dir)
    if not db_path.exists():
        return {"query": query, "results": []}

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id, path, start_line, end_line, embedding FROM chunks"
        ).fetchall()
        if not rows:
            return {"query": query, "results": []}

        query_vec = embed_texts([format_query_prompt(query)], base_url=base_url)[0]
        q_norm = float(np.linalg.norm(query_vec))
        if q_norm == 0.0:
            return {"query": query, "results": []}
        q_unit = query_vec / q_norm

        matrix = np.frombuffer(
            b"".join(row[4] for row in rows), dtype=np.float32
        ).reshape(len(rows), -1)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        safe_norms = np.where(norms == 0.0, 1.0, norms)
        scores = (matrix / safe_norms) @ q_unit

        top_indices = np.argsort(-scores)[:top_k]
        top_ids = [rows[idx][0] for idx in top_indices]
        placeholders = ",".join("?" for _ in top_ids)
        texts_by_id = dict(
            conn.execute(
                f"SELECT id, text FROM chunks WHERE id IN ({placeholders})", top_ids
            ).fetchall()
        )

    results = [
        {
            "path": rows[idx][1],
            "start_line": int(rows[idx][2]),
            "end_line": int(rows[idx][3]),
            "score": round(float(scores[idx]), 6),
            "text": texts_by_id[rows[idx][0]],
        }
        for idx in top_indices
    ]
    return {"query": query, "results": results}


def status_repo(
    root: Path,
    cache_dir: Path | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Return index statistics and vLLM health for root."""
    resolved_root = _require_dir(root)
    db_path = db_path_for_root(resolved_root, cache_dir=cache_dir)
    exists = db_path.exists()
    files_count = 0
    chunks_count = 0
    if exists:
        with sqlite3.connect(db_path) as conn:
            files_count = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            chunks_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    return {
        "root": str(resolved_root),
        "db": str(db_path),
        "exists": exists,
        "files": files_count,
        "chunks": chunks_count,
        "vllm_healthy": check_vllm_health(base_url=base_url),
    }


def clear_repo(root: Path, cache_dir: Path | None = None) -> dict[str, Any]:
    """Remove the SQLite index database for root if it exists."""
    resolved_root = root.resolve()
    db_path = db_path_for_root(resolved_root, cache_dir=cache_dir)
    removed = False
    if db_path.exists():
        db_path.unlink()
        removed = True
    return {"root": str(resolved_root), "db": str(db_path), "removed": removed}


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(description="Semantic code search via local vLLM.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_index = subparsers.add_parser("index", help="Index or update a repository.")
    p_index.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")
    p_index.add_argument(
        "--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="Embedding batch size."
    )
    p_index.add_argument("--rebuild", action="store_true", help="Drop and rebuild the index.")

    p_search = subparsers.add_parser("search", help="Search indexed code by natural language.")
    p_search.add_argument("query", help="Natural-language search query.")
    p_search.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")
    p_search.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="Number of results.")

    p_status = subparsers.add_parser("status", help="Show index and vLLM server status.")
    p_status.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")

    p_clear = subparsers.add_parser("clear", help="Delete the repository index.")
    p_clear.add_argument("--root", type=Path, default=Path("."), help="Repository root path.")

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning an exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "index":
            result = index_repo(args.root, batch_size=args.batch_size, rebuild=args.rebuild)
        elif args.command == "search":
            result = search_repo(args.query, args.root, top_k=args.top_k)
        elif args.command == "status":
            result = status_repo(args.root)
        elif args.command == "clear":
            result = clear_repo(args.root)
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2
    except (VLLMError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
