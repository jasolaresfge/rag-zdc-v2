"""Smoke tests de la API. Mockea el agente para no llamar a OpenAI."""
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from agents.rag_agent import AgentResponse
from api.dependencies import get_agent
from main import app


client = TestClient(app)


def test_health_endpoint_responds():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert "status" in body and "checks" in body


def test_chat_endpoint_returns_answer_with_mocked_agent():
    fake = MagicMock()
    fake.answer = AsyncMock(return_value=AgentResponse(
        answer="hola",
        sources=[],
        session_id="sid",
        processing_time_ms=10,
    ))
    app.dependency_overrides[get_agent] = lambda: fake
    try:
        r = client.post("/chat", json={"query": "hola"})
        assert r.status_code == 200
        assert r.json()["answer"] == "hola"
    finally:
        app.dependency_overrides.clear()
