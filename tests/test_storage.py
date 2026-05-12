"""Tests de la capa storage (ChromaDB embebido)."""
from unittest.mock import MagicMock

import pytest

from storage.vector_store import (
    ChromaVectorStore,
    SearchResult,
    VectorRecord,
    VectorStore,
    _csv_contains,
)


def test_vector_store_is_abstract():
    with pytest.raises(TypeError):
        VectorStore()  # type: ignore[abstract]


def test_record_and_result_dataclasses():
    r = VectorRecord(id="1", vector=[0.1, 0.2], payload={"k": "v"})
    assert r.payload == {"k": "v"}
    s = SearchResult(id="1", score=0.5, payload={})
    assert s.score == 0.5


def test_csv_contains():
    assert _csv_contains("1,2,5", "2") is True
    assert _csv_contains("1,2,5", "3") is False
    assert _csv_contains("", "1") is False
    assert _csv_contains(None, "1") is False
    assert _csv_contains(" 1 , 2 ", "1") is True


def test_chroma_filter_builder_handles_empty():
    assert ChromaVectorStore._build_where({}) is None
    assert ChromaVectorStore._build_where({"unknown": "x"}) is None


def test_chroma_filter_builder_single_condition():
    f = ChromaVectorStore._build_where({"storage_origin": "s3"})
    assert f == {"storage_origin": "s3"}


def test_chroma_filter_builder_combines_with_and():
    f = ChromaVectorStore._build_where(
        {"file_types": ["application/pdf"], "storage_origin": "s3"}
    )
    assert "$and" in f
    assert len(f["$and"]) == 2


def test_chroma_filter_excludes_company_owner():
    """company_owner se post-filtra; no debe aparecer en where."""
    f = ChromaVectorStore._build_where({"company_owner": 5})
    assert f is None


def test_chroma_filter_drops_invalid_dates():
    f = ChromaVectorStore._build_where({"date_from": "string", "date_to": ""})
    assert f is None


# ---- ChromaVectorStore con cliente mockeado ----

def _make_store(mock_collection):
    store = ChromaVectorStore.__new__(ChromaVectorStore)
    store.persist_path = "/tmp/x"
    store._client = MagicMock()
    store._collections = {"col": mock_collection}
    return store


def test_chroma_upsert_noop_on_empty():
    col = MagicMock()
    store = _make_store(col)
    store.upsert("col", [])
    col.upsert.assert_not_called()


def test_chroma_upsert_strips_none_metadata_and_extracts_text():
    col = MagicMock()
    store = _make_store(col)
    rec = VectorRecord(
        id="r1",
        vector=[0.1, 0.2],
        payload={"file_id": "abc", "page": None, "text": "contenido"},
    )
    store.upsert("col", [rec])
    args = col.upsert.call_args.kwargs
    assert args["ids"] == ["r1"]
    assert args["embeddings"] == [[0.1, 0.2]]
    assert args["metadatas"] == [{"file_id": "abc"}]  # None y text excluidos
    assert args["documents"] == ["contenido"]


def test_chroma_search_maps_results_and_score():
    col = MagicMock()
    col.query.return_value = {
        "ids": [["r1"]],
        "distances": [[0.1]],
        "metadatas": [[{"file_name": "a.pdf"}]],
        "documents": [["texto"]],
    }
    store = _make_store(col)
    out = store.search("col", [0.0] * 8, top_k=1)
    assert len(out) == 1
    assert out[0].id == "r1"
    assert out[0].score == pytest.approx(0.9)
    assert out[0].payload["file_name"] == "a.pdf"
    assert out[0].payload["text"] == "texto"


def test_chroma_search_post_filters_company_owner():
    col = MagicMock()
    col.query.return_value = {
        "ids": [["r1", "r2", "r3"]],
        "distances": [[0.1, 0.2, 0.3]],
        "metadatas": [[
            {"file_name": "a.pdf", "company_owners": "1,2"},
            {"file_name": "b.pdf", "company_owners": "5,9"},
            {"file_name": "c.pdf", "company_owners": "5"},
        ]],
        "documents": [["t1", "t2", "t3"]],
    }
    store = _make_store(col)
    out = store.search("col", [0.0] * 8, top_k=2, filters={"company_owner": 5})
    assert [r.payload["file_name"] for r in out] == ["b.pdf", "c.pdf"]
    # Sobre-recuperación: top_k * 3
    assert col.query.call_args.kwargs["n_results"] == 6


def test_chroma_get_file_md5_returns_value():
    col = MagicMock()
    col.get.return_value = {"metadatas": [{"md5": "abc123"}]}
    store = _make_store(col)
    assert store.get_file_md5("col", "fid") == "abc123"


def test_chroma_get_file_md5_none_when_absent():
    col = MagicMock()
    col.get.return_value = {"metadatas": []}
    store = _make_store(col)
    assert store.get_file_md5("col", "fid") is None


def test_chroma_healthcheck_swallows_exceptions():
    store = ChromaVectorStore.__new__(ChromaVectorStore)
    store._client = MagicMock()
    store._collections = {}
    store._client.list_collections.side_effect = RuntimeError("boom")
    assert store.healthcheck() is False


def test_chroma_round_trip_with_real_persistent_client(tmp_path):
    """Integración real: upsert + search en una colección efímera."""
    pytest.importorskip("chromadb")
    store = ChromaVectorStore(persist_path=str(tmp_path))
    store.ensure_collection("zdc_test", vector_size=4)
    store.upsert(
        "zdc_test",
        [
            VectorRecord(
                id="a",
                vector=[1.0, 0.0, 0.0, 0.0],
                payload={
                    "file_id": "f1", "file_name": "a.pdf", "mime_type": "application/pdf",
                    "storage_origin": "filesystem", "md5": "x", "text": "contenido A",
                },
            ),
            VectorRecord(
                id="b",
                vector=[0.0, 1.0, 0.0, 0.0],
                payload={
                    "file_id": "f2", "file_name": "b.pdf", "mime_type": "application/pdf",
                    "storage_origin": "filesystem", "md5": "y", "text": "contenido B",
                },
            ),
        ],
    )
    hits = store.search("zdc_test", [1.0, 0.0, 0.0, 0.0], top_k=1)
    assert hits[0].payload["file_name"] == "a.pdf"
    assert hits[0].payload["text"] == "contenido A"

    assert store.get_file_md5("zdc_test", "f1") == "x"
    store.delete_by_file_id("zdc_test", "f1")
    assert store.get_file_md5("zdc_test", "f1") is None
