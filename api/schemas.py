"""Pydantic models para request/response."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


# ---------------- /chat ----------------

class ChatFilters(BaseModel):
    file_types: Optional[list[str]] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    tags: Optional[list[str]] = None

    @field_validator("date_from", "date_to", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        # Swagger UI manda "string" como placeholder; trátalos como None.
        if v in (None, "", "string"):
            return None
        return v


class ChatRequest(BaseModel):
    query: str
    session_id: Optional[str] = None
    filters: Optional[ChatFilters] = None
    # Compat con referencia (puede llegar via /rag_answer wrapper):
    usuario: Optional[str] = None
    company_owner: Optional[int] = None


class SourceCitation(BaseModel):
    document_name: str
    page: Optional[int] = None
    section: Optional[str] = None
    sheet: Optional[str] = None
    relevance_score: float
    storage_origin: Literal["filesystem", "s3"]
    file_path: str
    file_id: Optional[str] = None
    # Campos enriquecidos (replican zdc_rag legacy: img_base64 + click-file tag).
    # Sólo se incluyen en la respuesta cuando el agente los popula.
    preview: Optional[str] = None
    redirect: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceCitation]
    session_id: str
    processing_time_ms: int


# ---------------- /ingest ----------------

class IngestRequest(BaseModel):
    source: Literal["all", "filesystem", "s3"] = "all"
    directory: Optional[str] = None
    incremental: bool = True


class IngestResponse(BaseModel):
    discovered: int
    skipped_unchanged: int
    processed: int
    failed: int
    duration_seconds: float


# ---------------- /health ----------------

class HealthCheck(BaseModel):
    sql_server: bool
    vector_store: bool
    colivara: bool
    s3: bool


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "down"]
    checks: HealthCheck
    version: str = Field(default="0.1.0")


# ---------------- /documents ----------------

class DocumentSummary(BaseModel):
    file_id: str
    file_name: str
    file_path: str
    storage_origin: Literal["filesystem", "s3"]
    mime_type: Optional[str] = None
    md5: Optional[str] = None
    modified_at: Optional[str] = None
    chunk_count: int
    bucket: Optional[str] = None
    prefix: Optional[str] = None


class DocumentListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[DocumentSummary]


class DocumentChunk(BaseModel):
    chunk_id: str
    page: Optional[int] = None
    sheet: Optional[str] = None
    section_title: Optional[str] = None
    preview: Optional[str] = None
    text: Optional[str] = None


class DocumentDetail(DocumentSummary):
    chunks: list[DocumentChunk]
