"""
Inyección de dependencias FastAPI.

Cada `get_*` instancia (lazy + cacheado) un componente. Los routes piden lo
que necesitan vía `Depends(...)`. Mantiene los handlers desacoplados de
implementaciones concretas (Dependency Inversion).
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Optional

from agents.harness_agent import HarnessRagAgent
from agents.rag_agent import RagAgent
from config import settings
from harness.memory import MemoryStore
from ingestion.chunker import Chunker
from ingestion.embedder import Embedder
from ingestion.loaders.docx_loader import DocxLoader
from ingestion.loaders.excel_loader import ExcelLoader
from ingestion.loaders.image_loader import ImageLoader
from ingestion.loaders.pdf_loader import PdfLoader
from ingestion.orchestrator import IngestionOrchestrator
from sources.base_source import BaseSource
from sources.filesystem_source import FilesystemSource
from sources.s3_source import S3Source
from storage.sql_client import SqlClient
from storage.vector_store import ChromaVectorStore, VectorStore
from tools.colivara_search import ColiVaraSearchTool
from tools.vector_search import VectorSearchTool

_ALL_EXTENSIONS = (
    ".pdf", ".docx", ".doc",
    ".xlsx", ".xls", ".csv",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".webp",
)

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_sql_client() -> SqlClient:
    return SqlClient(
        connection_string=settings.sql_odbc_connection_string,
        pool_size=settings.sql_pool_size,
        pool_timeout=settings.sql_pool_timeout,
        pool_recycle=settings.sql_pool_recycle,
    )


@lru_cache(maxsize=1)
def get_vector_store() -> VectorStore:
    store = ChromaVectorStore(persist_path=settings.chroma_persist_path)
    # Chroma es embebido — la colección se crea al primer uso (idempotente).
    store.ensure_collection(settings.chroma_collection, vector_size=0)
    return store


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    return Embedder(
        model=settings.openai_embedding_model,
        api_key=settings.openai_api_key,
    )


@lru_cache(maxsize=1)
def get_colivara_client() -> Optional[Any]:
    """Cliente ColiVara. Devuelve None si no hay api key configurada."""
    if not settings.colivara_api_key:
        return None
    try:
        from colivara_py import ColiVara  # type: ignore
    except ImportError:
        logger.warning("colivara_py no instalado")
        return None
    return ColiVara(api_key=settings.colivara_api_key, base_url=settings.colivara_base_url)


@lru_cache(maxsize=1)
def get_s3_client() -> Optional[Any]:
    """Cliente boto3 S3. Devuelve None si faltan credenciales."""
    if not (settings.aws_access_key_id and settings.aws_secret_access_key):
        return None
    import boto3  # local import: boto3 es pesado al arrancar
    return boto3.client(
        "s3",
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key,
        region_name=settings.aws_region,
    )


@lru_cache(maxsize=1)
def get_vector_search_tool() -> VectorSearchTool:
    return VectorSearchTool(
        vector_store=get_vector_store(),
        embedder=get_embedder(),
        collection=settings.chroma_collection,
    )


@lru_cache(maxsize=1)
def get_colivara_search_tool() -> Optional[ColiVaraSearchTool]:
    client = get_colivara_client()
    if client is None:
        return None
    return ColiVaraSearchTool(client, settings.colivara_collection)


@lru_cache(maxsize=1)
def get_agent() -> RagAgent:
    return RagAgent(
        vector_search=get_vector_search_tool(),
        colivara_search=get_colivara_search_tool(),
        openai_api_key=settings.openai_api_key,
        model=settings.openai_model,
        retrieval_top_k=settings.retrieval_top_k,
        rerank_top_k=settings.rerank_top_k,
    )


@lru_cache(maxsize=1)
def get_memory_store() -> MemoryStore:
    return MemoryStore()


@lru_cache(maxsize=1)
def get_harness_agent() -> HarnessRagAgent:
    return HarnessRagAgent(
        vector_search=get_vector_search_tool(),
        colivara_search=get_colivara_search_tool(),
        openai_api_key=settings.openai_api_key,
        model=settings.openai_model,
        fast_model=settings.openai_model_fast,
        retrieval_top_k=settings.retrieval_top_k,
        rerank_top_k=settings.rerank_top_k,
        memory=get_memory_store(),
    )


@lru_cache(maxsize=1)
def _get_sources() -> list[BaseSource]:
    sources: list[BaseSource] = []
    if settings.local_directories:
        sources.append(FilesystemSource(
            directories=settings.local_directories,
            allowed_extensions=_ALL_EXTENSIONS,
        ))
    s3_client = get_s3_client()
    if s3_client is not None:
        sources.append(S3Source(
            sql_client=get_sql_client(),
            bucket_query=settings.s3_bucket_query,
            boto_client=s3_client,
            allowed_extensions=_ALL_EXTENSIONS,
        ))
    return sources


@lru_cache(maxsize=1)
def get_orchestrator() -> IngestionOrchestrator:
    return IngestionOrchestrator(
        sources=_get_sources(),
        loaders=[PdfLoader(), DocxLoader(), ExcelLoader(), ImageLoader()],
        chunker=Chunker(size=settings.chunk_size, overlap=settings.chunk_overlap),
        embedder=get_embedder(),
        vector_store=get_vector_store(),
        collection=settings.chroma_collection,
        colivara_client=get_colivara_client(),
    )
