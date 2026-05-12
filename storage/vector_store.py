"""
Abstracción sobre el vector DB (Dependency Inversion).

Backend actual: ChromaDB embebido (in-process, persiste a disco). Sin servicio
externo. El agente y el orchestrator dependen de la interfaz `VectorStore`,
no de Chroma directamente — cambiar a otro backend = nueva implementación,
sin tocar el resto.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

logger = logging.getLogger(__name__)


def _coerce_iso(v: Any) -> Optional[str]:
    """Normaliza a ISO-8601 string. Devuelve None si no es coercible."""
    if v in (None, "", "string"):
        return None
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v).isoformat()
        except ValueError:
            logger.debug("date filter ignorado (no ISO): %r", v)
            return None
    return None


@dataclass
class VectorRecord:
    id: str
    vector: list[float]
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResult:
    id: str
    score: float
    payload: dict[str, Any]


class VectorStore(ABC):
    @abstractmethod
    def ensure_collection(self, name: str, vector_size: int) -> None: ...

    @abstractmethod
    def upsert(self, name: str, records: list[VectorRecord]) -> None: ...

    @abstractmethod
    def search(
        self,
        name: str,
        vector: list[float],
        top_k: int,
        filters: Optional[dict[str, Any]] = None,
    ) -> list[SearchResult]: ...

    @abstractmethod
    def delete_by_file_id(self, name: str, file_id: str) -> None: ...

    @abstractmethod
    def get_file_md5(self, name: str, file_id: str) -> Optional[str]: ...

    @abstractmethod
    def healthcheck(self) -> bool: ...

    @abstractmethod
    def list_documents(
        self,
        name: str,
        limit: int = 100,
        offset: int = 0,
        storage_origin: Optional[str] = None,
        mime_type: Optional[str] = None,
        search: Optional[str] = None,
    ) -> tuple[list[dict], int]:
        """Devuelve (documentos_únicos_por_file_id, total). Sin embeddings."""

    @abstractmethod
    def get_document_chunks(
        self,
        name: str,
        file_id: str,
        include_text: bool = False,
    ) -> list[dict]:
        """Chunks de un file_id. Incluye documents (text) si include_text=True."""


class ChromaVectorStore(VectorStore):
    """ChromaDB persistente. La colección se crea al primer uso (idempotente).

    Convención de payload (compat con `metadata.py` y la referencia ColiVara):
        file_id, file_name, file_path, storage_origin, mime_type, md5,
        modified_at, page, sheet, section_title, company_owners, text

    Nota: el campo `text` se almacena en el slot `documents` de Chroma (no en
    metadata) y se reinjecta al payload en lectura.
    """

    def __init__(self, persist_path: str) -> None:
        import chromadb  # import diferido para no pagar al cargar el módulo
        from chromadb.config import Settings as ChromaSettings

        self.persist_path = persist_path
        self._client = chromadb.PersistentClient(
            path=persist_path,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collections: dict[str, Any] = {}

    # ---------- collection ----------

    def _collection(self, name: str):
        if name not in self._collections:
            self._collections[name] = self._client.get_or_create_collection(
                name=name,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collections[name]

    def ensure_collection(self, name: str, vector_size: int) -> None:
        # Chroma infiere la dimensión del primer add; vector_size es informativo.
        self._collection(name)

    # ---------- writes ----------

    def upsert(self, name: str, records: list[VectorRecord]) -> None:
        if not records:
            return
        col = self._collection(name)
        ids = [r.id for r in records]
        embeddings = [r.vector for r in records]
        # Chroma rechaza valores None en metadata; los filtramos.
        # Y `text` va al slot `documents`, no a metadata.
        metadatas = [
            {k: v for k, v in r.payload.items() if k != "text" and v is not None}
            for r in records
        ]
        documents = [str(r.payload.get("text", "")) for r in records]
        col.upsert(
            ids=ids,
            embeddings=embeddings,
            metadatas=metadatas,
            documents=documents,
        )

    def delete_by_file_id(self, name: str, file_id: str) -> None:
        col = self._collection(name)
        col.delete(where={"file_id": file_id})

    # ---------- reads ----------

    def search(
        self,
        name: str,
        vector: list[float],
        top_k: int,
        filters: Optional[dict[str, Any]] = None,
    ) -> list[SearchResult]:
        col = self._collection(name)
        where = self._build_where(filters or {})

        # `company_owner` se post-filtra: el campo se almacena como CSV y Chroma
        # no soporta `contains` sobre metadatos string. Sobre-recuperamos y
        # filtramos en Python.
        company_owner = (filters or {}).get("company_owner")
        n_results = top_k * 3 if company_owner is not None else top_k

        result = col.query(
            query_embeddings=[vector],
            n_results=n_results,
            where=where,
            include=["metadatas", "distances", "documents"],
        )

        ids = (result.get("ids") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        docs = (result.get("documents") or [[]])[0]

        out: list[SearchResult] = []
        for rid, dist, meta, doc in zip(ids, distances, metas, docs):
            meta = meta or {}
            if company_owner is not None:
                if not _csv_contains(meta.get("company_owners"), str(company_owner)):
                    continue
            payload = dict(meta)
            payload["text"] = doc
            # Chroma con cosine devuelve distancia (menor = más similar).
            score = 1.0 - float(dist)
            out.append(SearchResult(id=str(rid), score=score, payload=payload))
            if len(out) >= top_k:
                break
        return out

    def get_file_md5(self, name: str, file_id: str) -> Optional[str]:
        try:
            col = self._collection(name)
            res = col.get(where={"file_id": file_id}, limit=1, include=["metadatas"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_file_md5(%s) failed: %s", file_id, exc)
            return None
        metas = res.get("metadatas") or []
        if not metas:
            return None
        return (metas[0] or {}).get("md5")

    def list_documents(
        self,
        name: str,
        limit: int = 100,
        offset: int = 0,
        storage_origin: Optional[str] = None,
        mime_type: Optional[str] = None,
        search: Optional[str] = None,
    ) -> tuple[list[dict], int]:
        col = self._collection(name)

        # Reusamos _build_where con sólo los filtros soportados nativamente.
        # `search` se aplica en Python post-deduplicación (Chroma no tiene LIKE).
        # TODO(perf): para colecciones >100k chunks, considerar un índice
        # SQLite paralelo con (file_id -> metadata) para evitar barrer toda la
        # colección por cada listado.
        where = self._build_where(
            {"storage_origin": storage_origin, "file_types": [mime_type] if mime_type else None}
        )

        res = col.get(where=where, include=["metadatas"])
        metas = res.get("metadatas") or []

        # Dedup por file_id, contando chunks.
        docs_by_id: dict[str, dict] = {}
        for meta in metas:
            meta = meta or {}
            fid = meta.get("file_id")
            if not fid:
                continue
            entry = docs_by_id.get(fid)
            if entry is None:
                docs_by_id[fid] = {
                    "file_id": fid,
                    "file_name": meta.get("file_name") or "",
                    "file_path": meta.get("file_path") or "",
                    "storage_origin": meta.get("storage_origin") or "filesystem",
                    "mime_type": meta.get("mime_type"),
                    "md5": meta.get("md5"),
                    "modified_at": meta.get("modified_at"),
                    "bucket": meta.get("bucket"),
                    "prefix": meta.get("prefix"),
                    "chunk_count": 1,
                }
            else:
                entry["chunk_count"] += 1

        items = list(docs_by_id.values())

        if search:
            needle = search.lower()
            items = [
                d for d in items
                if needle in (d["file_name"] or "").lower()
                or needle in (d["file_path"] or "").lower()
            ]

        items.sort(key=lambda d: (d["file_name"] or "").lower())
        total = len(items)
        page = items[offset : offset + limit]
        return page, total

    def get_document_chunks(
        self,
        name: str,
        file_id: str,
        include_text: bool = False,
    ) -> list[dict]:
        col = self._collection(name)
        include = ["metadatas"] + (["documents"] if include_text else [])
        # Si include_text es False igual necesitamos `documents` para el preview;
        # lo pedimos siempre — el coste es bajo vs. embeddings.
        if "documents" not in include:
            include.append("documents")
        res = col.get(where={"file_id": file_id}, include=include)
        ids = res.get("ids") or []
        metas = res.get("metadatas") or []
        docs = res.get("documents") or []

        out: list[dict] = []
        for cid, meta, doc in zip(ids, metas, docs):
            meta = meta or {}
            text = doc or ""
            # Adjuntamos los campos a nivel de documento en cada chunk para que
            # el caller pueda reconstruir el summary sin una segunda consulta.
            # Pydantic descarta los extras al instanciar DocumentChunk.
            out.append({
                "chunk_id": str(cid),
                "page": meta.get("page"),
                "sheet": meta.get("sheet"),
                "section_title": meta.get("section_title"),
                "preview": text[:200] if text else None,
                "text": text if include_text else None,
                "_file_id": meta.get("file_id"),
                "_file_name": meta.get("file_name"),
                "_file_path": meta.get("file_path"),
                "_storage_origin": meta.get("storage_origin"),
                "_mime_type": meta.get("mime_type"),
                "_md5": meta.get("md5"),
                "_modified_at": meta.get("modified_at"),
                "_bucket": meta.get("bucket"),
                "_prefix": meta.get("prefix"),
            })
        # Ordenar por página (None al final) para una lectura predecible.
        out.sort(key=lambda c: (c["page"] is None, c["page"] if c["page"] is not None else 0))
        return out

    # ---------- ops ----------

    def healthcheck(self) -> bool:
        try:
            self._client.list_collections()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Chroma healthcheck failed: %s", exc)
            return False

    # ---------- internals ----------

    @staticmethod
    def _build_where(filters: dict[str, Any]) -> Optional[dict[str, Any]]:
        conditions: list[dict[str, Any]] = []

        file_types = filters.get("file_types")
        if file_types:
            conditions.append({"mime_type": {"$in": list(file_types)}})

        storage_origin = filters.get("storage_origin")
        if storage_origin:
            conditions.append({"storage_origin": storage_origin})

        date_from = _coerce_iso(filters.get("date_from"))
        if date_from:
            conditions.append({"modified_at": {"$gte": date_from}})
        date_to = _coerce_iso(filters.get("date_to"))
        if date_to:
            conditions.append({"modified_at": {"$lte": date_to}})

        # `company_owner` no entra aquí — se aplica en post-filtering.

        if not conditions:
            return None
        if len(conditions) == 1:
            return conditions[0]
        return {"$and": conditions}


def _csv_contains(csv_value: Any, needle: str) -> bool:
    if not csv_value or not isinstance(csv_value, str):
        return False
    return needle in {tok.strip() for tok in csv_value.split(",") if tok.strip()}
