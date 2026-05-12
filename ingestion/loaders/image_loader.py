"""
Image loader. OCR con pytesseract (rápido, local). El captioning vía LLM
multimodal queda detrás de un flag — se activa cuando se quiera enriquecer
imágenes con poco texto pero contenido visual relevante.

ColiVara se encarga aparte de la búsqueda visual; este loader produce solo el
texto que entra al vector store textual.
"""
from __future__ import annotations

import io
import logging

from PIL import Image

from .base_loader import BaseLoader, LoadedDocument, LoadedSection

logger = logging.getLogger(__name__)


class ImageLoader(BaseLoader):
    extensions = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".webp")

    def __init__(self, ocr_lang: str = "spa+eng", enable_llm_caption: bool = False) -> None:
        self.ocr_lang = ocr_lang
        self.enable_llm_caption = enable_llm_caption

    def load(self, file_path: str, raw_bytes: bytes) -> LoadedDocument:
        text = self._ocr(raw_bytes)
        sections = [
            LoadedSection(
                text=text or "(imagen sin texto OCR detectable)",
                metadata={"ocr_chars": len(text)},
            )
        ]
        return LoadedDocument(
            file_path=file_path,
            file_name=file_path.rsplit("/", 1)[-1],
            mime_type=_guess_image_mime(file_path),
            sections=sections,
        )

    def _ocr(self, raw_bytes: bytes) -> str:
        try:
            import pytesseract
        except ImportError:
            logger.warning("pytesseract no instalado; OCR desactivado")
            return ""
        try:
            image = Image.open(io.BytesIO(raw_bytes))
            return pytesseract.image_to_string(image, lang=self.ocr_lang).strip()
        except Exception as exc:  # noqa: BLE001 — OCR es best-effort
            logger.warning("OCR falló: %s", exc)
            return ""


def _guess_image_mime(file_path: str) -> str:
    ext = file_path.lower().rsplit(".", 1)[-1]
    return {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "gif": "image/gif",
        "bmp": "image/bmp",
        "tiff": "image/tiff",
        "webp": "image/webp",
    }.get(ext, "image/octet-stream")
