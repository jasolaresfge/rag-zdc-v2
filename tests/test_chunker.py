"""Tests del chunker."""
import pytest

from ingestion.chunker import Chunker
from ingestion.loaders.base_loader import LoadedSection


def test_chunker_initializes_with_settings():
    c = Chunker(size=500, overlap=50)
    assert c.size == 500
    assert c.overlap == 50


def test_chunker_rejects_overlap_geq_size():
    with pytest.raises(ValueError):
        Chunker(size=100, overlap=100)


def test_chunker_passes_through_short_text():
    c = Chunker(size=1000, overlap=100)
    out = c.chunk(
        [LoadedSection(text="Hola mundo", page=1, section_title="Intro")],
        mime_type="application/pdf",
    )
    assert len(out) == 1
    assert out[0].text == "Hola mundo"
    assert out[0].metadata["page"] == 1
    assert out[0].metadata["section_title"] == "Intro"


def test_chunker_splits_long_text_with_overlap():
    text = ("párrafo. " * 200).strip()  # ~1800 chars
    c = Chunker(size=500, overlap=100)
    out = c.chunk([LoadedSection(text=text)], mime_type="application/pdf")
    assert len(out) >= 3
    # Cada chunk no excede demasiado el tamaño nominal.
    assert all(len(ch.text) <= 600 for ch in out)


def test_chunker_keeps_table_intact_when_small():
    table = "| a | b |\n|---|---|\n| 1 | 2 |"
    c = Chunker(size=1000, overlap=100)
    out = c.chunk(
        [LoadedSection(text=table, sheet="Sheet1")],
        mime_type="text/csv",
    )
    assert len(out) == 1
    assert out[0].text == table
    assert out[0].metadata["sheet"] == "Sheet1"


def test_chunker_skips_empty_sections():
    c = Chunker(size=200, overlap=50)
    out = c.chunk(
        [LoadedSection(text=""), LoadedSection(text="real")],
        mime_type="application/pdf",
    )
    assert len(out) == 1
    assert out[0].text == "real"
