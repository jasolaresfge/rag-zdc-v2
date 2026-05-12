"""
Verifier (guardrail post-generación).

Comprueba que la respuesta esté fundamentada en los chunks recuperados usando
un LLM rápido con salida JSON estricta. Fallback conservador: si el verifier
falla, asumimos grounded=True para no romper el SLA.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Optional

from openai import OpenAI

from agents.prompts import VERIFIER_TEMPLATE

logger = logging.getLogger(__name__)


@dataclass
class VerificationResult:
    grounded: bool
    unsupported_claims: list[str]


class Verifier:
    def __init__(
        self,
        client: Optional[OpenAI] = None,
        model: str = "gpt-4o-mini",
        max_context_chars: int = 12000,
        max_answer_chars: int = 4000,
    ) -> None:
        self._client = client
        self._model = model
        self._max_context_chars = max_context_chars
        self._max_answer_chars = max_answer_chars

    def verify(self, answer: str, context: str) -> VerificationResult:
        if self._client is None or not answer.strip() or not context.strip():
            return VerificationResult(grounded=True, unsupported_claims=[])

        ctx = context[: self._max_context_chars]
        ans = answer[: self._max_answer_chars]
        prompt = VERIFIER_TEMPLATE.format(context=ctx, answer=ans)

        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "system",
                        "content": "Devuelves ÚNICAMENTE JSON válido, sin texto extra.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content or "{}"
            data = json.loads(raw)
            return VerificationResult(
                grounded=bool(data.get("grounded", True)),
                unsupported_claims=list(data.get("unsupported_claims") or []),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Verifier falló, asumiendo grounded: %s", exc)
            return VerificationResult(grounded=True, unsupported_claims=[])
