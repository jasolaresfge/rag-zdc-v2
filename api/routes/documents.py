"""GET /documents y GET /documents/{file_id} — inspección del índice vectorial."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.dependencies import get_vector_store
from api.schemas import (
    DocumentChunk,
    DocumentDetail,
    DocumentListResponse,
    DocumentSummary,
)
from api.security import require_api_key
from config import settings
from storage.vector_store import VectorStore

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    storage_origin: Optional[Literal["filesystem", "s3"]] = None,
    mime_type: Optional[str] = None,
    search: Optional[str] = None,
    vector_store: VectorStore = Depends(get_vector_store),
) -> DocumentListResponse:
    items, total = vector_store.list_documents(
        name=settings.chroma_collection,
        limit=limit,
        offset=offset,
        storage_origin=storage_origin,
        mime_type=mime_type,
        search=search,
    )
    return DocumentListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[DocumentSummary(**d) for d in items],
    )


@router.get("/documents/{file_id:path}", response_model=DocumentDetail)
async def get_document(
    file_id: str,
    include_text: bool = Query(False),
    vector_store: VectorStore = Depends(get_vector_store),
) -> DocumentDetail:
    chunks = vector_store.get_document_chunks(
        name=settings.chroma_collection,
        file_id=file_id,
        include_text=include_text,
    )
    if not chunks:
        raise HTTPException(status_code=404, detail="Documento no encontrado")

    # Los campos doc-level vienen con prefijo `_` en cada chunk (ver
    # ChromaVectorStore.get_document_chunks). Los leemos del primer chunk para
    # construir el summary sin una segunda consulta al vector store.
    head = chunks[0]
    summary = DocumentSummary(
        file_id=head.get("_file_id") or file_id,
        file_name=head.get("_file_name") or "",
        file_path=head.get("_file_path") or "",
        storage_origin=head.get("_storage_origin") or "filesystem",
        mime_type=head.get("_mime_type"),
        md5=head.get("_md5"),
        modified_at=head.get("_modified_at"),
        chunk_count=len(chunks),
        bucket=head.get("_bucket"),
        prefix=head.get("_prefix"),
    )
    return DocumentDetail(
        **summary.model_dump(),
        chunks=[DocumentChunk(**c) for c in chunks],
    )
