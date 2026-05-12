"""POST /chat/v2 — endpoint del agente RAG con patrón AI Harness."""
from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Depends

from agents.harness_agent import HarnessRagAgent
from api.dependencies import get_harness_agent
from api.schemas import ChatRequest, ChatResponse, SourceCitation
from api.security import require_api_key

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.post("/chat/v2", response_model=ChatResponse, response_model_exclude_unset=True)
async def chat_v2(
    payload: ChatRequest,
    agent: HarnessRagAgent = Depends(get_harness_agent),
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
