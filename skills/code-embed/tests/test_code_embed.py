"""Behavioral tests for code_embed.py."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import code_embed


def _fake_embed(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
    """Return deterministic unit-length float32 vectors for any text batch."""
    return [np.ones(4, dtype=np.float32) for _ in texts]


def test_load_embedignore_parses_comments_and_blanks(tmp_path: Path) -> None:
    """FILT-U1: load_embedignore ignores blank lines and # comments."""
    (tmp_path / ".embedignore").write_text(
        "# Ignore fixtures\n\nfixtures/*\n  *.generated.ts  \n# trailing comment\n",
        encoding="utf-8",
    )
    assert code_embed.load_embedignore(tmp_path) == ["fixtures/*", "*.generated.ts"]


def test_max_file_bytes_boundary(tmp_path: Path) -> None:
    """FILT-U2: exact MAX_FILE_BYTES (512 KiB) is included; +1 byte is skipped."""
    limit = code_embed.MAX_FILE_BYTES
    assert limit == 524_288

    exact = tmp_path / "exact.txt"
    exact.write_bytes(b"a" * limit)
    over = tmp_path / "over.txt"
    over.write_bytes(b"a" * (limit + 1))

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        result = code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    assert result["indexed_files"] == 1
    assert result["skipped_large_files"] == ["over.txt"]


def test_index_skips_minified_maps_and_build_dirs(tmp_path: Path) -> None:
    """FILT-A1: skip dist/, *.min.js, *.map, and index only source files."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("def hello():\n    return 'hi'\n", encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "app.js").write_text("console.log('built');\n", encoding="utf-8")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "lib.min.js").write_text("var a=1;\n", encoding="utf-8")
    (tmp_path / "app.js.map").write_text('{"version":3}\n', encoding="utf-8")

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        result = code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    assert result["indexed_files"] == 1
    assert result["skipped_large_files"] == []


def test_index_respects_embedignore(tmp_path: Path) -> None:
    """FILT-A2: .embedignore patterns exclude matching relative paths."""
    (tmp_path / ".embedignore").write_text("fixtures/*\n", encoding="utf-8")
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "sample.json").write_text('{"a": 1}\n', encoding="utf-8")
    (tmp_path / "app.py").write_text("print('ok')\n", encoding="utf-8")

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        result = code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    # .embedignore itself + app.py = 2, or if .embedignore is indexed; fixtures/sample.json is excluded
    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        search_res = code_embed.search_repo("sample", tmp_path, cache_dir=tmp_path / ".cache")
    paths = [item["path"] for item in search_res["results"]]
    assert "fixtures/sample.json" not in paths
    assert "app.py" in paths
    assert result["indexed_files"] >= 1


def test_index_skips_large_sql_dump_and_reports_it(tmp_path: Path) -> None:
    """FILT-A3: files over 512 KiB are skipped and listed in skipped_large_files."""
    (tmp_path / "big.sql").write_bytes(b"INSERT INTO t VALUES (1);\n" * 25_000)
    (tmp_path / "small.py").write_text("x = 1\n", encoding="utf-8")

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        result = code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    assert result["indexed_files"] == 1
    assert result["skipped_large_files"] == ["big.sql"]


def test_is_ignored_path_variants() -> None:
    """Direct unit tests for multi-segment dirs, leading slashes, and bare dir names."""
    patterns = ["vendor/bundle/", "fixtures", "generated/*.ts"]
    assert code_embed.is_ignored_path(Path("vendor/bundle/gem.rb"), patterns) is True
    assert code_embed.is_ignored_path(Path("fixtures/data.json"), patterns) is True
    assert code_embed.is_ignored_path(Path("generated/api.ts"), patterns) is True
    assert code_embed.is_ignored_path(Path("src/app.ts"), patterns) is False
    assert code_embed.is_ignored_path(Path(".embedignore"), patterns) is True


def test_non_utf8_embedignore_does_not_crash(tmp_path: Path) -> None:
    """Invalid UTF-8 bytes in .embedignore fall back to empty patterns."""
    (tmp_path / ".embedignore").write_bytes(b"\xff\xfe\x00invalid")
    assert code_embed.load_embedignore(tmp_path) == []


def test_large_binary_and_ignored_files_excluded_from_skipped_large(tmp_path: Path) -> None:
    """Large binary files and ignored build files are not reported in skipped_large_files."""
    (tmp_path / "weights.bin").write_bytes(b"\x00" * (code_embed.MAX_FILE_BYTES + 100))
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "huge.js").write_bytes(b"a" * (code_embed.MAX_FILE_BYTES + 100))
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        result = code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    assert result["indexed_files"] == 1
    assert result["skipped_large_files"] == []


def test_git_discover_files_respects_gitignore_and_filters(tmp_path: Path) -> None:
    """Git-tracked and untracked non-ignored files are discovered; gitignored and SKIP_PATTERNS are skipped."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("secret.txt\n", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("do not index\n", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("print(1)\n", encoding="utf-8")

    discovered = code_embed.discover_files(tmp_path)
    rels = [p.relative_to(tmp_path).as_posix() for p in discovered]
    assert "app.py" in rels
    assert "secret.txt" not in rels
    assert "package-lock.json" not in rels
