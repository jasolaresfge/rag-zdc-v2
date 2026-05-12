"""
RagAgent: pipeline RAG determinista de una pasada.

Razón de diseño: el SLA p95 < 8s no se cumple cómodamente con tool-calling
multi-paso (cada vuelta = embedding + búsqueda + roundtrip al LLM). Para el
flujo "una pregunta → una respuesta con fuentes" usamos un pipeline cerrado:

  embed(query) → vector_store.search → context engineering → openai.chat
                                                          → parse sources

Cuando se requiera razonamiento multi-paso (planner que descompone, decide
entre vector vs visual, re-pregunta), se le envuelve un `agno.Agent` por
encima reutilizando los mismos tools en `tools/`.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

from openai import OpenAI

from agents.prompts import load_soul
from storage.vector_store import SearchResult
from tools.colivara_search import ColiVaraSearchTool
from tools.vector_search import VectorSearchTool

logger = logging.getLogger(__name__)


@dataclass
class AgentResponse:
    answer: str
    sources: list[dict[str, Any]]
    session_id: str
    processing_time_ms: int


class RagAgent:
    """Pipeline RAG determinista. Stateless — la sesión vive en MemoryStore."""

    def __init__(
        self,
        vector_search: VectorSearchTool,
        colivara_search: Optional[ColiVaraSearchTool],
        openai_api_key: str,
        model: str,
        retrieval_top_k: int = 8,
        rerank_top_k: int = 4,
    ) -> None:
        self._client = OpenAI(api_key=openai_api_key)
        self._vector_search = vector_search
        self._colivara_search = colivara_search
        self._model = model
        self._retrieval_top_k = retrieval_top_k
        self._rerank_top_k = rerank_top_k
        self._soul = load_soul()

    async def answer(
        self,
        query: str,
        session_id: str,
        filters: Optional[dict[str, Any]] = None,
        usuario: Optional[str] = None,
        company_owner: Optional[int] = None,
    ) -> AgentResponse:
        started = time.perf_counter()

        merged_filters = dict(filters or {})
        if company_owner is not None:
            merged_filters["company_owner"] = company_owner

        hits = await asyncio.to_thread(
            self._vector_search,
            query,
            self._retrieval_top_k,
            merged_filters or None,
        )
        top = hits[: self._rerank_top_k]

        if not top:
            return AgentResponse(
                answer="No encontré información sobre esto en los documentos disponibles.",
                sources=[],
                session_id=session_id,
                processing_time_ms=int((time.perf_counter() - started) * 1000),
            )

        context_block = self._build_context(top)
        answer_text = await asyncio.to_thread(
            self._call_llm, query, context_block
        )

        return AgentResponse(
            answer=answer_text,
            sources=[self._to_citation(h) for h in top],
            session_id=session_id,
            processing_time_ms=int((time.perf_counter() - started) * 1000),
        )

    # ---------- internals ----------

    @staticmethod
    def _build_context(hits: list[SearchResult]) -> str:
        lines: list[str] = []
        for idx, h in enumerate(hits, start=1):
            p = h.payload
            ref = p.get("file_name", "documento")
            page = p.get("page")
            section = p.get("section_title") or p.get("sheet")
            header_bits = [f"[^{idx}] {ref}"]
            if page:
                header_bits.append(f"pág. {page}")
            if section:
                header_bits.append(f'sección "{section}"')
            header = " — ".join(header_bits)
            lines.append(f"{header}\n{p.get('text', '')}")
        return "\n\n---\n\n".join(lines)

    def _call_llm(self, query: str, context: str) -> str:
        user_prompt = (
            f"Pregunta del usuario:\n{query}\n\n"
            "Contexto recuperado (cada bloque inicia con [^N] y la referencia):\n"
            f"{context}\n\n"
            "Responde en español siguiendo las reglas del system prompt. "
            "Ancla cada afirmación con [^N] y termina con el bloque de "
            "**Referencias:** mapeando cada [^N] al documento."
        )
        resp = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": self._soul},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
        )
        return resp.choices[0].message.content or ""

    @staticmethod
    def _to_citation(hit: SearchResult) -> dict[str, Any]:
        p = hit.payload
        section = p.get("section_title") or p.get("sheet")
        return {
            "document_name": p.get("file_name", "documento"),
            "page": p.get("page"),
            "section": section,
            "sheet": p.get("sheet"),
            "relevance_score": float(hit.score),
            "storage_origin": p.get("storage_origin", "filesystem"),
            "file_path": p.get("file_path", ""),
            "file_id": p.get("file_id"),
        }
