"""Entrypoint FastAPI."""
import logging

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import chat, chat_v2, documents, health, ingest
from config import settings

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

app = FastAPI(
    title="ZDC RAG Agent",
    version="0.1.0",
    description="Agente RAG multi-formato para ZonaConocimiento.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://localhost:5173",
        "https://innova.genesisempresarial.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, tags=["health"])
app.include_router(chat.router, tags=["chat"])
app.include_router(chat_v2.router, tags=["chat-v2"])
app.include_router(ingest.router, tags=["ingest"])
app.include_router(documents.router, tags=["documents"])


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,
    )
