"""
HarnessRagAgent: pipeline RAG con el patrón AI Harness.

Ciclo: Planner → Memory → Retrieve (multi-tool, paralelo) → ContextEngine
       → LLM(soul) → Verifier (con un único retry si la respuesta no está
       fundamentada).

Stateless excepto por MemoryStore (sesión por session_id).
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Optional

from openai import OpenAI

from agents.prompts import (
    INTENT_CLASSIFIER_TEMPLATE,
    QUERY_TRANSFORM_TEMPLATE,
    load_soul,
)
from agents.rag_agent import AgentResponse
from harness.context_engine import Chunk, ContextEngine
from harness.memory import MemoryStore, Turn
from harness.planner import Planner, SubQuery
from harness.verifier import Verifier
from storage.vector_store import SearchResult
from tools.colivara_search import ColiVaraSearchTool
from tools.vector_search import VectorSearchTool

logger = logging.getLogger(__name__)


class HarnessRagAgent:
    def __init__(
        self,
        vector_search: VectorSearchTool,
        colivara_search: Optional[ColiVaraSearchTool],
        openai_api_key: str,
        model: str,
        fast_model: str,
        retrieval_top_k: int = 8,
        rerank_top_k: int = 4,
        max_context_tokens: int = 8000,
        memory: Optional[MemoryStore] = None,
    ) -> None:
        self._client = OpenAI(api_key=openai_api_key)
        self._vector_search = vector_search
        self._colivara_search = colivara_search
        self._model = model
        self._fast_model = fast_model
        self._retrieval_top_k = retrieval_top_k
        self._rerank_top_k = rerank_top_k
        self._soul = load_soul()
        self._memory = memory or MemoryStore()
        self._planner = Planner(client=self._client, model=fast_model)
        self._context_engine = ContextEngine(max_tokens=max_context_tokens)
        self._verifier = Verifier(client=self._client, model=fast_model)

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

        # 1. Memoria + reescritura de query dependiente del contexto.
        session = self._memory.get(session_id)
        rewritten = await asyncio.to_thread(self._rewrite_query, query, session.turns)

        # 1.5. Clasificación de intención — corta antes del retrieval para
        # smalltalk (saludos/cortesía) y preguntas fuera del dominio documental.
        intent = await asyncio.to_thread(self._classify_intent, rewritten, session.turns)
        if intent in ("smalltalk", "out_of_scope"):
            answer_text = self._conversational_response(intent, query)
            self._memory.append(session_id, Turn(role="user", content=query))
            self._memory.append(session_id, Turn(role="assistant", content=answer_text))
            return AgentResponse(
                answer=answer_text,
                sources=[],
                session_id=session_id,
                processing_time_ms=int((time.perf_counter() - started) * 1000),
            )

        # 2. Planner.
        subqueries = await asyncio.to_thread(self._planner.plan, rewritten)
        if not subqueries:
            subqueries = [SubQuery(text=rewritten)]

        # 3. Retrieval multi-tool en paralelo.
        chunks = await self._retrieve_all(subqueries, merged_filters, usuario, company_owner)

        # 4. Context engineering.
        selected = self._context_engine.select(chunks, rewritten)

        if not selected:
            answer_text = "No encontré información sobre esto en los documentos disponibles."
            self._memory.append(session_id, Turn(role="user", content=query))
            self._memory.append(session_id, Turn(role="assistant", content=answer_text))
            return AgentResponse(
                answer=answer_text,
                sources=[],
                session_id=session_id,
                processing_time_ms=int((time.perf_counter() - started) * 1000),
            )

        # 5. LLM call.
        context_block = self._build_context(selected)
        answer_text = await asyncio.to_thread(self._call_llm, rewritten, context_block)
        answer_text = self._sanitize_answer(answer_text)

        # 6. Verifier + posible retry único.
        verification = await asyncio.to_thread(
            self._verifier.verify, answer_text, context_block
        )
        if not verification.grounded:
            logger.info(
                "Verifier no-grounded; retry con sub-queries ajustadas (%d claims)",
                len(verification.unsupported_claims),
            )
            adjusted_subs = self._adjust_subqueries(subqueries, verification.unsupported_claims)
            extra_chunks = await self._retrieve_all(
                adjusted_subs, merged_filters, usuario, company_owner
            )
            merged = self._merge_chunks(selected, extra_chunks)
            selected_retry = self._context_engine.select(merged, rewritten)
            if selected_retry:
                context_block = self._build_context(selected_retry)
                selected = selected_retry
                retry_text = await asyncio.to_thread(
                    self._call_llm, rewritten, context_block
                )
                retry_verification = await asyncio.to_thread(
                    self._verifier.verify, retry_text, context_block
                )
                retry_text = self._sanitize_answer(retry_text)
                if retry_verification.grounded:
                    answer_text = retry_text
                else:
                    answer_text = (
                        retry_text
                        + "\n\n---\n"
                        "> ⚠️ **Respuesta parcial:** parte de la información "
                        "anterior no está completamente respaldada por los "
                        "documentos disponibles. Verifica los puntos relevantes "
                        "directamente en las fuentes citadas."
                    )

        # 7. Persistir turno.
        self._memory.append(session_id, Turn(role="user", content=query))
        self._memory.append(session_id, Turn(role="assistant", content=answer_text))

        return AgentResponse(
            answer=answer_text,
            sources=[self._to_citation(c) for c in selected],
            session_id=session_id,
            processing_time_ms=int((time.perf_counter() - started) * 1000),
        )

    # ---------- internals ----------

    def _classify_intent(self, query: str, turns: list[Turn]) -> str:
        """Devuelve 'smalltalk' | 'out_of_scope' | 'domain'."""
        convo_lines = []
        for t in turns[-4:]:
            convo_lines.append(f"{t.role}: {t.content}")
        convo_lines.append(f"user: {query}")
        prompt = INTENT_CLASSIFIER_TEMPLATE.format(conversation="\n".join(convo_lines))
        try:
            resp = self._client.chat.completions.create(
                model=self._fast_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=8,
            )
            raw = (resp.choices[0].message.content or "").strip().upper()
            if "SMALLTALK" in raw:
                return "smalltalk"
            if "OUT_OF_SCOPE" in raw or "OUT-OF-SCOPE" in raw:
                return "out_of_scope"
            return "domain"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Intent classifier falló (%s); asumo domain.", exc)
            return "domain"

    @staticmethod
    def _conversational_response(intent: str, query: str) -> str:
        """Respuestas canónicas para turnos que no requieren retrieval."""
        if intent == "smalltalk":
            ql = (query or "").strip().lower()
            farewells = ("adiós", "adios", "chao", "hasta luego", "nos vemos", "bye")
            thanks = ("gracias", "muchas gracias", "thanks")
            if any(w in ql for w in farewells):
                return (
                    "¡Hasta luego! Cuando necesites consultar un documento de "
                    "ZonaConocimiento, aquí estaré."
                )
            if any(w in ql for w in thanks):
                return "Con gusto. ¿Algo más que quieras consultar de los documentos?"
            # Saludo / identidad / cortesía por defecto.
            return (
                "Hola, soy el **asistente documental de ZonaConocimiento (ZDC)**. "
                "Puedo ayudarte a encontrar información en los documentos "
                "corporativos indexados (políticas, procedimientos, manuales, "
                "contratos, hojas de cálculo).\n\n"
                "¿Qué documento o tema quieres consultar?"
            )
        # out_of_scope
        return (
            "Esa pregunta está **fuera del alcance** de este asistente. "
            "Solo respondo consultas sobre los documentos corporativos indexados "
            "en ZonaConocimiento (políticas, procedimientos, manuales, contratos, "
            "hojas de cálculo).\n\n"
            "Si tienes una consulta documental, reformúlala y con gusto la atiendo."
        )

    def _rewrite_query(self, query: str, turns: list[Turn]) -> str:
        if not turns:
            return query
        # Sólo reescribir si la query parece dependiente del contexto.
        ql = query.strip().lower()
        if len(ql) > 80 and "?" in ql:
            return query
        dependent_markers = (
            "y de", "y el", "y la", "y los", "y las", "y para", "y en",
            "ese", "esa", "esos", "esas", "eso", "esto", "anterior",
            "y qué", "y cuál", "y cuándo", "y cómo",
        )
        if not any(m in ql for m in dependent_markers) and len(ql) > 20:
            return query

        convo_lines = []
        for t in turns[-6:]:
            convo_lines.append(f"{t.role}: {t.content}")
        convo_lines.append(f"user: {query}")
        prompt = QUERY_TRANSFORM_TEMPLATE.format(conversation="\n".join(convo_lines))

        try:
            resp = self._client.chat.completions.create(
                model=self._fast_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
            )
            text = (resp.choices[0].message.content or "").strip()
            if not text or text == "NOT_APPLICABLE":
                return query
            return text
        except Exception as exc:  # noqa: BLE001
            logger.warning("Query rewrite falló: %s", exc)
            return query

    async def _retrieve_all(
        self,
        subqueries: list[SubQuery],
        filters: dict[str, Any],
        usuario: Optional[str],
        company_owner: Optional[int],
    ) -> list[Chunk]:
        tasks: list[asyncio.Future] = []
        for sub in subqueries:
            tasks.append(
                asyncio.to_thread(
                    self._vector_search,
                    sub.text,
                    self._retrieval_top_k,
                    filters or None,
                )
            )
            if sub.use_visual and self._colivara_search is not None:
                tasks.append(
                    asyncio.to_thread(
                        self._colivara_search,
                        sub.text,
                        self._rerank_top_k,
                        usuario,
                        company_owner,
                    )
                )

        results = await asyncio.gather(*tasks, return_exceptions=True)
        chunks: list[Chunk] = []
        for r in results:
            if isinstance(r, Exception):
                logger.warning("Retrieval task falló: %s", r)
                continue
            for item in r:
                chunks.append(self._to_chunk(item))
        return chunks

    @staticmethod
    def _to_chunk(item: Any) -> Chunk:
        if isinstance(item, SearchResult):
            payload = dict(item.payload)
            return Chunk(
                text=payload.get("text") or "",
                score=float(item.score),
                metadata={
                    **payload,
                    "_origin": "vector",
                },
            )
        # ColiVara dict-like.
        meta = dict(item.get("metadata") or {})
        img_b64 = item.get("img_base64") or ""
        if img_b64 and not img_b64.startswith("data:image"):
            img_b64 = f"data:image/png;base64,{img_b64}"
        return Chunk(
            text=meta.get("text") or item.get("document_name", ""),
            score=float(item.get("score") or 0.0),
            metadata={
                "file_name": item.get("document_name"),
                "document_name": item.get("document_name"),
                "page": item.get("page"),
                "section_title": meta.get("section_title"),
                "sheet": meta.get("sheet"),
                "storage_origin": meta.get("storage_origin", "filesystem"),
                "file_path": meta.get("file_path", ""),
                "file_id": meta.get("file_id") or meta.get("fileuuid"),
                "fileuuid": meta.get("fileuuid"),
                "nombre_archivo": meta.get("NombreArchivo"),
                "img_base64": img_b64,
                "_origin": "colivara",
            },
        )

    @staticmethod
    def _merge_chunks(a: list[Chunk], b: list[Chunk]) -> list[Chunk]:
        seen: set[tuple[Any, Any]] = set()
        out: list[Chunk] = []
        for c in list(a) + list(b):
            key = (c.metadata.get("file_name"), c.metadata.get("page"), c.text[:64])
            if key in seen:
                continue
            seen.add(key)
            out.append(c)
        return out

    @staticmethod
    def _adjust_subqueries(
        original: list[SubQuery], unsupported: list[str]
    ) -> list[SubQuery]:
        if not unsupported:
            return original
        # Cada claim no soportada se vuelve sub-query directa.
        adjusted = [SubQuery(text=c) for c in unsupported[:3] if c.strip()]
        return adjusted or original

    @staticmethod
    def _build_context(chunks: list[Chunk]) -> str:
        lines: list[str] = []
        for idx, c in enumerate(chunks, start=1):
            ref = c.metadata.get("file_name") or c.metadata.get("document_name") or "documento"
            page = c.metadata.get("page")
            section = c.metadata.get("section_title") or c.metadata.get("sheet")
            header_bits = [f"[^{idx}] {ref}"]
            if page:
                header_bits.append(f"pág. {page}")
            if section:
                header_bits.append(f'sección "{section}"')
            header = " — ".join(header_bits)
            lines.append(f"{header}\n{c.text}")
        return "\n\n---\n\n".join(lines)

    def _call_llm(self, query: str, context: str) -> str:
        user_prompt = (
            f"Pregunta del usuario:\n{query}\n\n"
            "Contexto recuperado (cada bloque inicia con [^N] y la referencia, "
            "úsalos sólo internamente para fundamentar tu respuesta):\n"
            f"{context}\n\n"
            "Responde en español siguiendo las reglas del system prompt.\n"
            "REGLAS DE FORMATO ESTRICTAS:\n"
            "- NO incluyas marcadores de cita inline en el texto: nada de "
            "[^1], [^2], [1], (ref 1), superíndices ni equivalentes.\n"
            "- NO agregues al final un bloque **Referencias:**, lista de fuentes, "
            "ni mención de páginas/secciones como cierre. Las fuentes se devuelven "
            "en un campo estructurado aparte.\n"
            "- Conserva markdown legítimo: encabezados, listas numeradas, "
            "negritas, saltos de línea.\n"
            "- Devuelve únicamente el cuerpo de la respuesta, limpio."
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
    def _to_citation(chunk: Chunk) -> dict[str, Any]:
        m = chunk.metadata
        section = m.get("section_title") or m.get("sheet")
        document_name = (
            m.get("nombre_archivo")
            or m.get("file_name")
            or m.get("document_name")
            or "documento"
        )
        citation: dict[str, Any] = {
            "document_name": document_name,
            "page": m.get("page"),
            "section": section,
            "sheet": m.get("sheet"),
            "relevance_score": float(chunk.score),
            "storage_origin": m.get("storage_origin", "filesystem"),
            "file_path": m.get("file_path", ""),
            "file_id": m.get("file_id"),
        }
        # Replicado del legacy zdc_rag (services/rag_service.py): la "preview"
        # es el render de la página citada como data URI, y la "redirección"
        # a Zona de Conocimiento es el tag <click-file> que la app web
        # interpreta para abrir el documento. Sólo se incluyen si existen.
        preview = m.get("img_base64")
        if preview:
            citation["preview"] = preview
        if document_name and document_name != "documento":
            citation["redirect"] = f"<click-file>{document_name}</click-file>"
        return citation

    _CITATION_MARKER_RE = re.compile(
        r"\s*(?:\[\^?\d+\]|\[ref\s*\d+\]|\(ref\s*\d+\))",
        flags=re.IGNORECASE,
    )
    _REFERENCES_BLOCK_RE = re.compile(
        r"\n+\s*(?:\*\*|__)?\s*Referencias\s*:?\s*(?:\*\*|__)?\s*\n[\s\S]*\Z",
        flags=re.IGNORECASE,
    )

    @classmethod
    def _sanitize_answer(cls, text: str) -> str:
        if not text:
            return text
        cleaned = cls._REFERENCES_BLOCK_RE.sub("", text)
        cleaned = cls._CITATION_MARKER_RE.sub("", cleaned)
        # Compactar espacios sobrantes que pudieran quedar tras quitar marcadores.
        cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()
