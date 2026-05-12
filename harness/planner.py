"""
Planner: descompone queries complejas en sub-queries y decide qué tools usar.

Heurística rápida primero (no añade latencia) y fallback a un LLM rápido cuando
la pregunta exhibe señales de multi-intent.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Optional

from openai import OpenAI

logger = logging.getLogger(__name__)


@dataclass
class SubQuery:
    text: str
    use_visual: bool = False


_VISUAL_HINTS = (
    "diagrama", "gráfic", "grafic", "tabla", "imagen", "figura",
    "layout", "captura", "foto", "esquema",
)
_MULTI_INTENT_PATTERN = re.compile(r"\?.*\?", re.DOTALL)
_CONJUNCTION_PATTERN = re.compile(
    r"\b(y\s+(?:cu[áa]l|cu[áa]ndo|c[óo]mo|qui[ée]n|d[óo]nde|qu[ée])|adem[áa]s|tambi[ée]n)\b",
    re.IGNORECASE,
)


_PLAN_PROMPT = """\
Eres un planner para un pipeline RAG en español. Recibes una pregunta del
usuario y devuelves entre 1 y 3 sub-queries autónomas que cubran la intención
completa. Si la pregunta es simple devuelve una sola sub-query igual a la
original. Marca use_visual=true sólo si la sub-query requiere inspeccionar
diagramas, tablas o elementos gráficos.

Devuelve ÚNICAMENTE JSON válido con esta forma:
{"subqueries": [{"text": "...", "use_visual": false}, ...]}

Pregunta: {query}
"""


class Planner:
    def __init__(
        self,
        client: Optional[OpenAI] = None,
        model: str = "gpt-4o-mini",
    ) -> None:
        self._client = client
        self._model = model

    def plan(self, query: str) -> list[SubQuery]:
        q = (query or "").strip()
        if not q:
            return []

        if self._is_simple(q):
            return [SubQuery(text=q, use_visual=self._has_visual_hint(q))]

        if self._client is None:
            # sin LLM disponible: split heurístico por conjunciones / signos
            parts = self._heuristic_split(q)
            return [SubQuery(text=p, use_visual=self._has_visual_hint(p)) for p in parts]

        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": "Devuelves JSON estricto, sin texto extra."},
                    {"role": "user", "content": _PLAN_PROMPT.replace("{query}", q)},
                ],
                temperature=0.0,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content or "{}"
            data = json.loads(raw)
            subs = data.get("subqueries") or []
            out: list[SubQuery] = []
            for s in subs[:3]:
                text = (s.get("text") or "").strip()
                if not text:
                    continue
                out.append(SubQuery(text=text, use_visual=bool(s.get("use_visual"))))
            return out or [SubQuery(text=q, use_visual=self._has_visual_hint(q))]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Planner LLM falló, fallback a query original: %s", exc)
            return [SubQuery(text=q, use_visual=self._has_visual_hint(q))]

    @staticmethod
    def _is_simple(q: str) -> bool:
        if len(q) < 80 and q.count("?") <= 1 and not _CONJUNCTION_PATTERN.search(q):
            return True
        if _MULTI_INTENT_PATTERN.search(q):
            return False
        if _CONJUNCTION_PATTERN.search(q):
            return False
        return len(q) < 140

    @staticmethod
    def _has_visual_hint(q: str) -> bool:
        ql = q.lower()
        return any(h in ql for h in _VISUAL_HINTS)

    @staticmethod
    def _heuristic_split(q: str) -> list[str]:
        # Split por '?' conservando partes con sentido; si no hay, devuelve la original.
        parts = [p.strip() + "?" for p in q.split("?") if p.strip()]
        if len(parts) >= 2:
            return parts[:3]
        # split por conjunciones
        chunks = re.split(_CONJUNCTION_PATTERN, q)
        cleaned = [c.strip(" ,.") for c in chunks if c and c.strip(" ,.")]
        if len(cleaned) >= 2:
            return cleaned[:3]
        return [q]
