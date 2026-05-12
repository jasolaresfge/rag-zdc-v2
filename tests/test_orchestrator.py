"""Tests del orchestrator con todos los colaboradores mockeados."""
from unittest.mock import MagicMock

from ingestion.orchestrator import IngestionOrchestrator
from sources.base_source import SourceFile


def _make_source(files: list[SourceFile], reads: dict[str, bytes]):
    src = MagicMock()
    src.__class__.__name__ = "FilesystemSource"  # bypass de discriminador interno
    src.list_files.return_value = iter(files)
    src.read_file.side_effect = lambda f: reads[f.identifier]
    return src


def test_orchestrator_skips_unchanged_files():
    sf = SourceFile(
        identifier="/x/a.pdf", file_name="a.pdf", storage_origin="filesystem",
        modified_at="2026-01-01T00:00:00+00:00", size_bytes=10,
    )
    src = _make_source([sf], {sf.identifier: b"hello"})

    loader = MagicMock(); loader.supports.return_value = True
    chunker = MagicMock()
    embedder = MagicMock()
    vstore = MagicMock()
    # md5("hello") == "5d41402abc4b2a76b9719d911017c592"
    vstore.get_file_md5.return_value = "5d41402abc4b2a76b9719d911017c592"

    orch = IngestionOrchestrator(
        sources=[src], loaders=[loader], chunker=chunker, embedder=embedder,
        vector_store=vstore, collection="c", max_workers=1,
    )
    stats = orch.run(incremental=True)
    assert stats.skipped_unchanged == 1
    assert stats.processed == 0
    loader.load.assert_not_called()
    vstore.upsert.assert_not_called()


def test_orchestrator_processes_new_file_end_to_end():
    sf = SourceFile(
        identifier="/x/a.pdf", file_name="a.pdf", storage_origin="filesystem",
        modified_at="2026-01-01T00:00:00+00:00", size_bytes=10,
    )
    src = _make_source([sf], {sf.identifier: b"hello"})

    loader = MagicMock()
    loader.supports.return_value = True
    fake_doc = MagicMock(mime_type="application/pdf", sections=["s1"])
    loader.load.return_value = fake_doc

    chunker = MagicMock()
    chunk = MagicMock(text="chunk-text", metadata={"page": 1, "sheet": None, "section_title": "T"})
    chunker.chunk.return_value = [chunk]

    embedder = MagicMock()
    embedder.embed.return_value = [[0.1, 0.2, 0.3]]

    vstore = MagicMock()
    vstore.get_file_md5.return_value = None  # archivo nuevo

    orch = IngestionOrchestrator(
        sources=[src], loaders=[loader], chunker=chunker, embedder=embedder,
        vector_store=vstore, collection="c", max_workers=1,
    )
    stats = orch.run(incremental=True)
    assert stats.processed == 1
    assert stats.skipped_unchanged == 0
    vstore.delete_by_file_id.assert_not_called()
    args, _ = vstore.upsert.call_args
    assert args[0] == "c"
    records = args[1]
    assert len(records) == 1
    payload = records[0].payload
    assert payload["file_name"] == "a.pdf"
    assert payload["md5"] == "5d41402abc4b2a76b9719d911017c592"
    assert payload["text"] == "chunk-text"


def test_orchestrator_reindexes_changed_file():
    sf = SourceFile(
        identifier="/x/a.pdf", file_name="a.pdf", storage_origin="filesystem",
        modified_at="2026-01-01T00:00:00+00:00", size_bytes=10,
    )
    src = _make_source([sf], {sf.identifier: b"new content"})

    loader = MagicMock(); loader.supports.return_value = True
    loader.load.return_value = MagicMock(mime_type="application/pdf", sections=["s"])

    chunker = MagicMock()
    chunker.chunk.return_value = [MagicMock(text="t", metadata={})]

    embedder = MagicMock(); embedder.embed.return_value = [[0.1]]

    vstore = MagicMock()
    vstore.get_file_md5.return_value = "old-md5-different"

    orch = IngestionOrchestrator(
        sources=[src], loaders=[loader], chunker=chunker, embedder=embedder,
        vector_store=vstore, collection="c", max_workers=1,
    )
    stats = orch.run(incremental=True)
    assert stats.processed == 1
    vstore.delete_by_file_id.assert_called_once()


def test_orchestrator_skips_when_no_loader():
    sf = SourceFile(
        identifier="/x/a.unknown", file_name="a.unknown", storage_origin="filesystem",
        modified_at="2026-01-01T00:00:00+00:00", size_bytes=0,
    )
    src = _make_source([sf], {sf.identifier: b""})

    orch = IngestionOrchestrator(
        sources=[src], loaders=[], chunker=MagicMock(), embedder=MagicMock(),
        vector_store=MagicMock(), collection="c", max_workers=1,
    )
    stats = orch.run(incremental=True)
    assert stats.skipped_unchanged == 1
    assert stats.processed == 0
