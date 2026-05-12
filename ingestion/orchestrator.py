"""
Orquestador de ingesta.

Flujo por archivo:
  1. Source.list_files() → SourceFile.
  2. Read bytes → md5.
  3. Si incremental y vector_store.get_file_md5(file_id) == md5 → skip.
  4. Si difiere y existía → delete_by_file_id (re-indexación limpia).
  5. Loader → LoadedDocument.
  6. Chunker → list[Chunk].
  7. Embedder.embed(textos).
  8. VectorStore.upsert(records con metadata canónica).

Paralelismo: ThreadPool sobre archivos. Loaders/embeddings I/O-bound.
"""
from __future__ import annotations

import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Iterable, Optional

from ingestion.chunker import Chunker
from ingestion.embedder import Embedder
from ingestion.loaders.base_loader import BaseLoader
from ingestion.metadata import derive_file_id, md5_of
from sources.base_source import BaseSource, SourceFile
from storage.vector_store import VectorRecord, VectorStore

logger = logging.getLogger(__name__)


@dataclass
class IngestStats:
    discovered: int = 0
    skipped_unchanged: int = 0
    processed: int = 0
    failed: int = 0
    duration_seconds: float = 0.0


class IngestionOrchestrator:
    def __init__(
        self,
        sources: list[BaseSource],
        loaders: list[BaseLoader],
        chunker: Chunker,
        embedder: Embedder,
        vector_store: VectorStore,
        collection: str,
        max_workers: int = 4,
        colivara_client=None,
    ) -> None:
        self.sources = sources
        self.loaders = loaders
        self.chunker = chunker
        self.embedder = embedder
        self.vector_store = vector_store
        self.collection = collection
        self.max_workers = max_workers
        self.colivara_client = colivara_client

    # ---------- public ----------

    def run(
        self,
        source: str = "all",
        directory: Optional[str] = None,
        incremental: bool = True,
    ) -> IngestStats:
        started = time.perf_counter()
        stats = IngestStats()

        files = list(self._discover(source, directory))
        stats.discovered = len(files)
        logger.info("Discovered %d files (source=%s)", stats.discovered, source)

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {
                pool.submit(self._process_one, src, f, incremental): f
                for src, f in files
            }
            for fut in as_completed(futures):
                f = futures[fut]
                try:
                    outcome = fut.result()
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Failed to process %s: %s", f.identifier, exc)
                    stats.failed += 1
                    continue
                if outcome == "skipped":
                    stats.skipped_unchanged += 1
                elif outcome == "processed":
                    stats.processed += 1

        stats.duration_seconds = round(time.perf_counter() - started, 3)
        logger.info(
            "Ingest done: discovered=%d processed=%d skipped=%d failed=%d in %.2fs",
            stats.discovered, stats.processed, stats.skipped_unchanged, stats.failed,
            stats.duration_seconds,
        )
        return stats

    # ---------- internals ----------

    def _discover(
        self, source: str, directory: Optional[str]
    ) -> Iterable[tuple[BaseSource, SourceFile]]:
        for src in self.sources:
            kind = "filesystem" if src.__class__.__name__.startswith("Filesystem") else "s3"
            if source != "all" and source != kind:
                continue
            for f in src.list_files():
                if directory and kind == "filesystem" and not f.identifier.startswith(directory):
                    continue
                yield src, f

    def _pick_loader(self, file_path: str) -> Optional[BaseLoader]:
        for loader in self.loaders:
            if loader.supports(file_path):
                return loader
        return None

    def _process_one(self, src: BaseSource, sf: SourceFile, incremental: bool) -> str:
        loader = self._pick_loader(sf.file_name)
        if loader is None:
            logger.warning("No loader for %s; skipping", sf.identifier)
            return "skipped"

        file_id = derive_file_id(sf.storage_origin, sf.identifier)

        raw = src.read_file(sf)
        digest = md5_of(raw)

        if incremental:
            existing = self.vector_store.get_file_md5(self.collection, file_id)
            if existing == digest:
                logger.debug("Unchanged, skip: %s", sf.identifier)
                return "skipped"
            if existing is not None:
                logger.info("Re-indexing changed file: %s", sf.identifier)
                self.vector_store.delete_by_file_id(self.collection, file_id)

        document = loader.load(sf.identifier, raw)
        chunks = self.chunker.chunk(document.sections, document.mime_type)
        if not chunks:
            logger.info("No chunks produced for %s", sf.identifier)
            return "skipped"

        vectors = self.embedder.embed([c.text for c in chunks])

        records = [
            VectorRecord(
                id=str(uuid.uuid4()),
                vector=vec,
                payload={
                    "file_id": file_id,
                    "file_name": sf.file_name,
                    "file_path": sf.identifier,
                    "storage_origin": sf.storage_origin,
                    "mime_type": document.mime_type,
                    "md5": digest,
                    "modified_at": sf.modified_at,
                    "page": chunk.metadata.get("page"),
                    "sheet": chunk.metadata.get("sheet"),
                    "section_title": chunk.metadata.get("section_title"),
                    "bucket": sf.bucket,
                    "prefix": sf.prefix,
                    "text": chunk.text,
                },
            )
            for chunk, vec in zip(chunks, vectors)
        ]
        self.vector_store.upsert(self.collection, records)
        return "processed"
