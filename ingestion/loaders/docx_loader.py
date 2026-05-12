"""
DOCX loader (python-docx).

Agrupa párrafos bajo el último heading visto. Cada heading inicia una sección.
Las tablas se serializan a markdown dentro de la sección activa.
.doc legacy: requiere conversión previa (libreoffice/antiword); falla
explícitamente con instrucciones.
"""
from __future__ import annotations

import io
import logging

from docx import Document

from .base_loader import BaseLoader, LoadedDocument, LoadedSection

logger = logging.getLogger(__name__)

_HEADING_PREFIX = "Heading"


class DocxLoader(BaseLoader):
    extensions = (".docx", ".doc")

    def load(self, file_path: str, raw_bytes: bytes) -> LoadedDocument:
        if file_path.lower().endswith(".doc"):
            raise NotImplementedError(
                f"Formato .doc legacy no soportado directamente: {file_path}. "
                "Conviértelo a .docx (libreoffice --headless --convert-to docx)."
            )

        doc = Document(io.BytesIO(raw_bytes))
        sections: list[LoadedSection] = []
        current_title: str | None = None
        current_buffer: list[str] = []

        def flush() -> None:
            if not current_buffer:
                return
            text = "\n".join(current_buffer).strip()
            if text:
                sections.append(LoadedSection(text=text, section_title=current_title))
            current_buffer.clear()

        for para in doc.paragraphs:
            text = para.text.strip()
            style = (para.style.name or "") if para.style else ""
            if style.startswith(_HEADING_PREFIX):
                flush()
                current_title = text or current_title
                continue
            if text:
                current_buffer.append(text)

        for table in doc.tables:
            md = _table_to_markdown(table)
            if md:
                current_buffer.append(md)

        flush()

        # Si el documento no tenía ningún heading, devolvemos todo como una sola sección.
        if not sections:
            joined = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
            if joined:
                sections.append(LoadedSection(text=joined))

        return LoadedDocument(
            file_path=file_path,
            file_name=file_path.rsplit("/", 1)[-1],
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            sections=sections,
        )


def _table_to_markdown(table) -> str:
    rows = [[cell.text.strip().replace("\n", " ") for cell in row.cells] for row in table.rows]
    if not rows:
        return ""
    header = rows[0]
    md = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * len(header)) + " |"]
    for row in rows[1:]:
        md.append("| " + " | ".join(row) + " |")
    return "\n".join(md)
