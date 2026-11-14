"""Behavioral tests for code_embed.py."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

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


def test_embed_prompts_resilient_bisects_and_shrinks_on_400() -> None:
    """EMB-U1: bisect failing batch, keep valid items full-length, shrink offending item."""
    items = [
        ("a.py", code_embed.Chunk(1, 10, "ok1"), "title: a.py | text: ok1"),
        ("b.py", code_embed.Chunk(1, 10, "ok2"), "title: b.py | text: ok2"),
        ("c.py", code_embed.Chunk(1, 10, "x" * 2000), "title: c.py | text: " + "x" * 2000),
        ("d.py", code_embed.Chunk(1, 10, "ok4"), "title: d.py | text: ok4"),
    ]
    calls: list[list[str]] = []

    def fake_embed(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        calls.append(list(texts))
        if any(len(t) > 600 for t in texts):
            raise code_embed.VLLMError("HTTP 400: maximum context length exceeded", status_code=400)
        return [np.ones(4, dtype=np.float32) for _ in texts]

    with patch.object(code_embed, "embed_texts", side_effect=fake_embed):
        embedded, skipped = code_embed.embed_prompts_resilient(items, batch_size=4)

    assert len(embedded) == 4
    assert skipped == []
    assert [rel for rel, _chunk, _vec in embedded] == ["a.py", "b.py", "c.py", "d.py"]
    assert len(embedded[2][1].text) <= 600
    assert (embedded[2][1].start_line, embedded[2][1].end_line) == (1, 10)
    assert any(len(batch) == 2 for batch in calls)


def test_embed_prompts_resilient_skips_unshrinkable_chunk() -> None:
    """EMB-U2: skip single chunk that still fails HTTP 400 at MIN_CHUNK_CHARS (256)."""
    assert code_embed.MIN_CHUNK_CHARS == 256
    items = [
        ("dense.txt", code_embed.Chunk(1, 120, "z" * 1000), "title: dense.txt | text: " + "z" * 1000),
    ]

    def always_400(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        raise code_embed.VLLMError("HTTP 400: maximum context length exceeded", status_code=400)

    with patch.object(code_embed, "embed_texts", side_effect=always_400):
        embedded, skipped = code_embed.embed_prompts_resilient(items, batch_size=4)

    assert embedded == []
    assert skipped == [
        {
            "path": "dense.txt",
            "start_line": 1,
            "end_line": 120,
            "reason": "context_length_exceeded",
        }
    ]


def test_embed_prompts_resilient_raises_on_non_context_error() -> None:
    """EMB-U3: raise VLLMError immediately on HTTP 500 or connection errors without bisecting."""
    items = [
        ("a.py", code_embed.Chunk(1, 5, "a"), "title: a.py | text: a"),
        ("b.py", code_embed.Chunk(1, 5, "b"), "title: b.py | text: b"),
    ]
    call_count = 0

    def fail_500(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        nonlocal call_count
        call_count += 1
        raise code_embed.VLLMError("HTTP 500: internal server error", status_code=500)

    with (
        patch.object(code_embed, "embed_texts", side_effect=fail_500),
        pytest.raises(code_embed.VLLMError),
    ):
        code_embed.embed_prompts_resilient(items, batch_size=4)

    assert call_count == 1


def test_index_repo_survives_single_chunk_400(tmp_path: Path) -> None:
    """EMB-A1: index_repo completes and reports skipped_chunks when one chunk hits HTTP 400."""
    (tmp_path / "good.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (tmp_path / "dense.txt").write_text("q" * 1000 + "\n", encoding="utf-8")

    def selective_400(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        if any("dense.txt" in t for t in texts):
            raise code_embed.VLLMError("HTTP 400: context length exceeded", status_code=400)
        return [np.ones(4, dtype=np.float32) for _ in texts]

    with patch.object(code_embed, "embed_texts", side_effect=selective_400):
        result = code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    assert result["total_chunks"] == 1
    assert len(result["skipped_chunks"]) == 1
    assert result["skipped_chunks"][0]["path"] == "dense.txt"


@pytest.mark.parametrize(
    "exc",
    [
        code_embed.VLLMError("HTTP 400: Unknown model 'xyz'", status_code=400),
        code_embed.VLLMError("Could not reach vLLM endpoint", status_code=None),
    ],
)
def test_embed_prompts_resilient_raises_on_non_context_400_and_connection_error(
    exc: code_embed.VLLMError,
) -> None:
    """Non-context HTTP 400 and connection errors raise immediately without bisecting."""
    items = [
        ("a.py", code_embed.Chunk(1, 5, "a"), "title: a.py | text: a"),
        ("b.py", code_embed.Chunk(1, 5, "b"), "title: b.py | text: b"),
    ]
    call_count = 0

    def fail(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        nonlocal call_count
        call_count += 1
        raise exc

    with (
        patch.object(code_embed, "embed_texts", side_effect=fail),
        pytest.raises(code_embed.VLLMError),
    ):
        code_embed.embed_prompts_resilient(items, batch_size=4)

    assert call_count == 1


def test_embed_prompts_resilient_empty_and_small_unshrinkable_chunk() -> None:
    """Empty items make zero calls; <=256 char failing chunk skips without extra retries."""
    calls = 0

    def fail_400(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        nonlocal calls
        calls += 1
        raise code_embed.VLLMError("HTTP 400: maximum context length exceeded", status_code=400)

    with patch.object(code_embed, "embed_texts", side_effect=fail_400):
        assert code_embed.embed_prompts_resilient([], batch_size=4) == ([], [])
        assert calls == 0

        small = [("s.txt", code_embed.Chunk(1, 1, "x" * 200), "title: s.txt | text: " + "x" * 200)]
        emb, skipped = code_embed.embed_prompts_resilient(small, batch_size=4)
        assert emb == []
        assert len(skipped) == 1
        assert calls == 1


def test_embed_prompts_resilient_multiple_bad_chunks_across_partitions() -> None:
    """Odd batch with multiple failing chunks across both bisected halves recovers all valid chunks."""
    items = [
        ("bad1.txt", code_embed.Chunk(1, 10, "a" * 1000), "title: bad1.txt | text: " + "a" * 1000),
        ("ok1.py", code_embed.Chunk(1, 2, "ok1"), "title: ok1.py | text: ok1"),
        ("bad2.txt", code_embed.Chunk(1, 10, "b" * 1000), "title: bad2.txt | text: " + "b" * 1000),
        ("ok2.py", code_embed.Chunk(1, 2, "ok2"), "title: ok2.py | text: ok2"),
        ("ok3.py", code_embed.Chunk(1, 2, "ok3"), "title: ok3.py | text: ok3"),
    ]

    def fake_embed(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        if any(len(t) > 600 for t in texts):
            raise code_embed.VLLMError("HTTP 400: maximum context length exceeded", status_code=400)
        return [np.ones(4, dtype=np.float32) for _ in texts]

    with patch.object(code_embed, "embed_texts", side_effect=fake_embed):
        emb, skipped = code_embed.embed_prompts_resilient(items, batch_size=5)

    assert skipped == []
    assert [rel for rel, _chunk, _vec in emb] == ["bad1.txt", "ok1.py", "bad2.txt", "ok2.py", "ok3.py"]


def test_incremental_per_file_persistence_resumes_after_failure(tmp_path: Path) -> None:
    """PERS-A1: committed files before a mid-run VLLMError are skipped on resume."""
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("c = 3\n", encoding="utf-8")

    def fail_on_c(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        if any("c.py" in t for t in texts):
            raise code_embed.VLLMError("Could not reach vLLM endpoint", status_code=None)
        return [np.ones(4, dtype=np.float32) for _ in texts]

    with (
        patch.object(code_embed, "embed_texts", side_effect=fail_on_c),
        pytest.raises(code_embed.VLLMError),
    ):
        code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        resumed = code_embed.index_repo(tmp_path, cache_dir=tmp_path / ".cache")

    assert resumed["skipped_files"] == 2
    assert resumed["indexed_files"] == 1
    assert resumed["total_chunks"] == 3


def test_rebuild_clears_tables_before_first_file(tmp_path: Path) -> None:
    """PERS-U1: rebuild=True clears existing chunks and files before processing any file."""
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    cache = tmp_path / ".cache"

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        first = code_embed.index_repo(tmp_path, cache_dir=cache)
    assert first["total_chunks"] == 1

    # Add b.py and fail on a.py during rebuild; prior chunks must already be cleared
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")

    def fail_always(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        raise code_embed.VLLMError("server down", status_code=503)

    with (
        patch.object(code_embed, "embed_texts", side_effect=fail_always),
        pytest.raises(code_embed.VLLMError),
    ):
        code_embed.index_repo(tmp_path, rebuild=True, cache_dir=cache)

    status = code_embed.status_repo(tmp_path, cache_dir=cache)
    assert status["files"] == 0
    assert status["chunks"] == 0


def test_modified_and_deleted_files_update_chunks_cleanly(tmp_path: Path) -> None:
    """Modifying a file replaces its old chunks; deleting a file removes its chunks and row."""
    f1 = tmp_path / "one.py"
    f2 = tmp_path / "two.py"
    f1.write_text("v1 = 1\n", encoding="utf-8")
    f2.write_text("v2 = 2\n", encoding="utf-8")
    cache = tmp_path / ".cache"

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        first = code_embed.index_repo(tmp_path, cache_dir=cache)
        assert first["total_chunks"] == 2

        f1.write_text("v1_updated = 10\n", encoding="utf-8")
        f2.unlink()
        second = code_embed.index_repo(tmp_path, cache_dir=cache)
        assert second["indexed_files"] == 1
        assert second["removed_files"] == 1
        assert second["total_chunks"] == 1

        search_res = code_embed.search_repo("v1_updated", tmp_path, cache_dir=cache)
        assert len(search_res["results"]) == 1
        assert search_res["results"][0]["text"] == "v1_updated = 10"


def test_mid_run_failure_on_update_preserves_prior_chunks(tmp_path: Path) -> None:
    """Failing while re-indexing a modified file keeps its previous chunks intact."""
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text("a = 1\n", encoding="utf-8")
    b.write_text("b = 1\n", encoding="utf-8")
    cache = tmp_path / ".cache"

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        code_embed.index_repo(tmp_path, cache_dir=cache)

    a.write_text("a = 2\n", encoding="utf-8")
    b.write_text("b = 2\n", encoding="utf-8")

    def fail_on_b(texts: list[str], base_url: str | None = None, model: str = "m") -> list[np.ndarray]:
        if any("b.py" in t for t in texts):
            raise code_embed.VLLMError("server down", status_code=503)
        return [np.ones(4, dtype=np.float32) for _ in texts]

    with (
        patch.object(code_embed, "embed_texts", side_effect=fail_on_b),
        pytest.raises(code_embed.VLLMError),
    ):
        code_embed.index_repo(tmp_path, cache_dir=cache)

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        res = code_embed.search_repo("b", tmp_path, cache_dir=cache)
        b_chunks = [r["text"] for r in res["results"] if r["path"] == "b.py"]
        assert b_chunks == ["b = 1"]


def test_empty_file_persists_hash_and_is_skipped_next_run(tmp_path: Path) -> None:
    """Empty or whitespace-only file commits 0 chunks and is skipped on subsequent index."""
    (tmp_path / "empty.py").write_text("   \n\n", encoding="utf-8")
    cache = tmp_path / ".cache"

    with patch.object(code_embed, "embed_texts", side_effect=_fake_embed):
        first = code_embed.index_repo(tmp_path, cache_dir=cache)
        second = code_embed.index_repo(tmp_path, cache_dir=cache)

    assert first["indexed_files"] == 1
    assert first["total_chunks"] == 0
    assert second["skipped_files"] == 1
    assert second["indexed_files"] == 0


def test_multi_batch_file_atomicity_on_error(tmp_path: Path) -> None:
    """If batch 2 of a multi-batch file fails, zero chunks are committed for that file."""
    lines = "\n".join(f"line_{i} = {i}" for i in range(250))
    (tmp_path / "big.py").write_text(lines, encoding="utf-8")
    cache = tmp_path / ".cache"
    call_num = 0

    def fail_second_batch(
        texts: list[str], base_url: str | None = None, model: str = "m"
    ) -> list[np.ndarray]:
        nonlocal call_num
        call_num += 1
        if call_num >= 2:
            raise code_embed.VLLMError("server down", status_code=503)
        return [np.ones(4, dtype=np.float32) for _ in texts]

    with (
        patch.object(code_embed, "embed_texts", side_effect=fail_second_batch),
        pytest.raises(code_embed.VLLMError),
    ):
        code_embed.index_repo(tmp_path, batch_size=1, cache_dir=cache)

    status = code_embed.status_repo(tmp_path, cache_dir=cache)
    assert status["files"] == 0
    assert status["chunks"] == 0
