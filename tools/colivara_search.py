"""Tool: búsqueda visual/multimodal vía ColiVara."""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


class ColiVaraSearchTool:
    name = "colivara_search"
    description = (
        "Busca páginas de documentos por contenido visual (gráficos, "
        "diagramas, tablas, layout). Usar cuando la pregunta implique "
        "elementos visuales o cuando la búsqueda textual no sea suficiente."
    )

    def __init__(self, colivara_client, collection: str) -> None:
        self.client = colivara_client
        self.collection = collection

    def __call__(
        self,
        query: str,
        top_k: int = 4,
        usuario: Optional[str] = None,
        company_owner: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        if self.client is None:
            return []

        # Filtros compat con la metadata existente (CompanyOwners CSV).
        filter_obj = None
        if company_owner is not None:
            filter_obj = {
                "on": "document",
                "key": "CompanyOwners",
                "lookup": "contains",
                "value": str(company_owner),
            }

        try:
            response = self.client.search(
                query=query,
                collection_name=self.collection,
                top_k=top_k,
                query_filter=filter_obj,
            )
        except Exception as exc:  # noqa: BLE001 — degradación silenciosa
            logger.warning("ColiVara search failed: %s", exc)
            return []

        results: list[dict[str, Any]] = []
        items = getattr(response, "results", response) or []
        for item in items:
            metadata = getattr(item, "document_metadata", {}) or {}
            results.append({
                "document_name": getattr(item, "document_name", metadata.get("NombreArchivo", "")),
                "page": getattr(item, "page_number", None),
                "score": getattr(item, "normalized_score", getattr(item, "raw_score", 0.0)),
                "img_base64": getattr(item, "img_base64", ""),
                "metadata": metadata,
            })
        return results
