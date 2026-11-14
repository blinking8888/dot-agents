#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "numpy>=1.26",
# ]
# ///
"""Scout: semantic codebase exploration and search CLI backed by local embeddings."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_TOP_K = 5


def _resolve_code_embed_module() -> Any:
    """Locate and import code_embed module from known locations."""
    script_dir = Path(__file__).resolve().parent
    candidates = [
        script_dir.parent.parent / "code-embed" / "scripts",
        Path.home() / ".agents" / "skills" / "code-embed" / "scripts",
        Path.home() / ".gemini" / "skills" / "code-embed" / "scripts",
        Path.cwd() / "skills" / "code-embed" / "scripts",
    ]
    for c in candidates:
        if (c / "code_embed.py").is_file():
            resolved = str(c.resolve())
            if resolved not in sys.path:
                sys.path.insert(0, resolved)
            import code_embed

            return code_embed
    raise FileNotFoundError(
        "Could not locate code_embed.py. Ensure the code-embed skill is installed."
    )


code_embed = _resolve_code_embed_module()


def scout_search(
    query: str,
    root: Path,
    top_k: int = DEFAULT_TOP_K,
    cache_dir: Path | None = None,
    base_url: str | None = None,
    sync: bool = False,
) -> dict[str, Any]:
    """Search code semantically, automatically generating embeddings if missing."""
    if not query.strip():
        raise ValueError("query must not be empty")
    if top_k <= 0:
        raise ValueError("top_k must be positive")

    resolved_root = root.resolve()
    if not resolved_root.is_dir():
        raise ValueError(f"Target repository directory does not exist: {resolved_root}")

    status = code_embed.status_repo(resolved_root, cache_dir=cache_dir, base_url=base_url)
    auto_indexed = False

    if not status["exists"] or status["chunks"] == 0:
        print(
            f"[scout] No embeddings found for {resolved_root}. Generating embeddings...",
            file=sys.stderr,
        )
        code_embed.index_repo(resolved_root, cache_dir=cache_dir, base_url=base_url)
        auto_indexed = True
    elif sync:
        print(
            f"[scout] Synchronizing embeddings for {resolved_root}...",
            file=sys.stderr,
        )
        code_embed.index_repo(resolved_root, cache_dir=cache_dir, base_url=base_url)

    result = code_embed.search_repo(
        query=query,
        root=resolved_root,
        top_k=top_k,
        cache_dir=cache_dir,
        base_url=base_url,
    )
    if auto_indexed:
        result["auto_indexed"] = True
    return result


def scout_status(
    root: Path,
    cache_dir: Path | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Inspect index status and vLLM health for the target repository."""
    resolved_root = root.resolve()
    if not resolved_root.is_dir():
        raise ValueError(f"Target repository directory does not exist: {resolved_root}")
    return code_embed.status_repo(resolved_root, cache_dir=cache_dir, base_url=base_url)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Scout: semantic codebase search and exploration CLI."
    )
    subparsers = parser.add_subparsers(dest="command")

    p_search = subparsers.add_parser("search", help="Search codebase with natural language.")
    p_search.add_argument("query", help="Natural-language search query.")
    p_search.add_argument(
        "--root", type=Path, default=Path("."), help="Repository root path (default: current dir)."
    )
    p_search.add_argument(
        "--top-k", type=int, default=DEFAULT_TOP_K, help="Number of results (default: 5)."
    )
    p_search.add_argument(
        "--sync", action="store_true", help="Sync changed files into index before searching."
    )

    p_status = subparsers.add_parser("status", help="Show index and vLLM server status.")
    p_status.add_argument(
        "--root", type=Path, default=Path("."), help="Repository root path (default: current dir)."
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning an exit code."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if raw_args and raw_args[0] not in ("search", "status", "-h", "--help"):
        raw_args.insert(0, "search")

    parser = build_parser()
    args = parser.parse_args(raw_args)

    if not args.command:
        parser.print_help(sys.stderr)
        return 2

    try:
        if args.command == "search":
            result = scout_search(
                query=args.query,
                root=args.root,
                top_k=args.top_k,
                sync=args.sync,
            )
        elif args.command == "status":
            result = scout_status(args.root)
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2
    except (code_embed.VLLMError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
