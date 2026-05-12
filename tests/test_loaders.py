"""Tests de loaders."""
import io

import pytest
from PIL import Image

from ingestion.loaders.base_loader import BaseLoader
from ingestion.loaders.docx_loader import DocxLoader
from ingestion.loaders.excel_loader import ExcelLoader
from ingestion.loaders.image_loader import ImageLoader
from ingestion.loaders.pdf_loader import PdfLoader


def test_loader_supports_extension_match():
    loader = PdfLoader()
    assert loader.supports("doc.pdf") is True
    assert loader.supports("doc.PDF") is True
    assert loader.supports("doc.docx") is False


def test_base_loader_is_abstract():
    with pytest.raises(TypeError):
        BaseLoader()  # type: ignore[abstract]


def test_docx_loader_rejects_legacy_doc():
    loader = DocxLoader()
    with pytest.raises(NotImplementedError):
        loader.load("/x/legacy.doc", b"")


def test_excel_loader_reads_csv():
    loader = ExcelLoader()
    raw = b"a,b\n1,2\n3,4\n"
    doc = loader.load("/tmp/test.csv", raw)
    assert doc.mime_type == "text/csv"
    assert len(doc.sections) == 1
    assert "1" in doc.sections[0].text and "4" in doc.sections[0].text


def test_image_loader_returns_section_even_without_text():
    img = Image.new("RGB", (10, 10), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    loader = ImageLoader()
    doc = loader.load("/tmp/x.png", buf.getvalue())
    assert doc.mime_type == "image/png"
    assert len(doc.sections) == 1
