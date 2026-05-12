"""Tool: búsqueda semántica en vector store."""
from __future__ import annotations

import logging
from typing import Any, Optional

from ingestion.embedder import Embedder
from storage.vector_store import SearchResult, VectorStore

logger = logging.getLogger(__name__)


class VectorSearchTool:
    """Embebe la query y busca en el vector store. Filtros opcionales."""

    name = "vector_search"
    description = (
        "Busca chunks de documentos por similitud semántica. Usar para "
        "preguntas sobre contenido textual de políticas, manuales, contratos."
    )

    def __init__(
        self,
        vector_store: VectorStore,
        embedder: Embedder,
        collection: str,
    ) -> None:
        self.vector_store = vector_store
        self.embedder = embedder
        self.collection = collection

    def __call__(
        self,
        query: str,
        top_k: int = 8,
        filters: Optional[dict[str, Any]] = None,
    ) -> list[SearchResult]:
        vector = self.embedder.embed_one(query)
        return self.vector_store.search(
            name=self.collection,
            vector=vector,
            top_k=top_k,
            filters=filters,
        )
