"""POST /chat — endpoint principal del agente RAG."""
from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Depends

from agents.rag_agent import RagAgent
from api.dependencies import get_agent
from api.schemas import ChatRequest, ChatResponse, SourceCitation
from api.security import require_api_key

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    agent: RagAgent = Depends(get_agent),
) -> ChatResponse:
    session_id = payload.session_id or str(uuid.uuid4())
    started = time.perf_counter()
    result = await agent.answer(
        query=payload.query,
        session_id=session_id,
        filters=payload.filters.model_dump(exclude_none=True) if payload.filters else None,
        usuario=payload.usuario,
        company_owner=payload.company_owner,
    )
    elapsed_ms = result.processing_time_ms or int((time.perf_counter() - started) * 1000)
    return ChatResponse(
        answer=result.answer,
        sources=[SourceCitation(**s) for s in result.sources],
        session_id=session_id,
        processing_time_ms=elapsed_ms,
    )
