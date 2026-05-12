"""PDF loader (PyMuPDF). Una sección por página."""
from __future__ import annotations

import io
import logging

import fitz  # PyMuPDF

from .base_loader import BaseLoader, LoadedDocument, LoadedSection

logger = logging.getLogger(__name__)


class PdfLoader(BaseLoader):
    extensions = (".pdf",)

    def load(self, file_path: str, raw_bytes: bytes) -> LoadedDocument:
        sections: list[LoadedSection] = []
        with fitz.open(stream=io.BytesIO(raw_bytes), filetype="pdf") as doc:
            for idx, page in enumerate(doc, start=1):
                text = page.get_text("text").strip()
                if not text:
                    continue
                sections.append(
                    LoadedSection(
                        text=text,
                        page=idx,
                        section_title=_first_nonempty_line(text),
                        metadata={"page_count": doc.page_count},
                    )
                )
        return LoadedDocument(
            file_path=file_path,
            file_name=file_path.rsplit("/", 1)[-1],
            mime_type="application/pdf",
            sections=sections,
        )


def _first_nonempty_line(text: str, max_len: int = 120) -> str | None:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:max_len]
    return None
