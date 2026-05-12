"""Tests del RagAgent con mocks."""
import asyncio
from unittest.mock import MagicMock, patch

from agents.rag_agent import RagAgent
from storage.vector_store import SearchResult


def _make_agent(hits, llm_text="Respuesta. [^1]"):
    vsearch = MagicMock()
    vsearch.return_value = hits
    with patch("agents.rag_agent.OpenAI") as oai, \
         patch("agents.rag_agent.load_soul", return_value="SOUL"):
        client = MagicMock()
        oai.return_value = client
        agent = RagAgent(
            vector_search=vsearch,
            colivara_search=None,
            openai_api_key="x",
            model="gpt-4o",
            retrieval_top_k=4,
            rerank_top_k=2,
        )
    msg = MagicMock(); msg.content = llm_text
    choice = MagicMock(); choice.message = msg
    agent._client.chat.completions.create.return_value = MagicMock(choices=[choice])
    return agent, vsearch


def test_agent_returns_no_info_when_no_hits():
    agent, _ = _make_agent(hits=[])
    out = asyncio.run(agent.answer(query="¿algo?", session_id="s1"))
    assert "No encontré información" in out.answer
    assert out.sources == []


def test_agent_builds_citations_from_payload():
    hit = SearchResult(
        id="r1",
        score=0.91,
        payload={
            "file_name": "GFA-PO-007.pdf",
            "file_path": "/docs/GFA-PO-007.pdf",
            "file_id": "abc",
            "storage_origin": "filesystem",
            "page": 3,
            "section_title": "4.2 Específicos",
            "text": "Están facultados los gerentes...",
        },
    )
    agent, vsearch = _make_agent(hits=[hit])
    out = asyncio.run(agent.answer(query="¿quién autoriza viáticos?", session_id="s2"))
    assert out.answer.startswith("Respuesta")
    assert len(out.sources) == 1
    assert out.sources[0]["document_name"] == "GFA-PO-007.pdf"
    assert out.sources[0]["page"] == 3
    assert out.sources[0]["section"] == "4.2 Específicos"
    assert out.sources[0]["relevance_score"] == 0.91


def test_agent_merges_company_owner_into_filters():
    hit = SearchResult(id="r", score=0.5, payload={"file_name": "x.pdf", "text": "t"})
    agent, vsearch = _make_agent(hits=[hit])
    asyncio.run(agent.answer(query="q", session_id="s", company_owner=5))
    args, _ = vsearch.call_args
    # args = (query, top_k, filters)
    assert args[2]["company_owner"] == 5


def test_agent_respects_rerank_top_k():
    hits = [
        SearchResult(id=str(i), score=1.0 - i * 0.1, payload={"file_name": f"f{i}.pdf", "text": "t"})
        for i in range(6)
    ]
    agent, _ = _make_agent(hits=hits)
    out = asyncio.run(agent.answer(query="q", session_id="s"))
    assert len(out.sources) == 2  # rerank_top_k=2
