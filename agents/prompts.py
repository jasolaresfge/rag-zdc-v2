"""System prompts y templates para el agente.

`soul.md` se carga al arrancar y se inyecta como system prompt base. Los
templates aquí son piezas reutilizables (transformación de query, verificación,
etc.).
"""
from pathlib import Path

from config import settings

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _resolve_soul_path() -> Path:
    path = Path(settings.soul_file)
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return path


def load_soul() -> str:
    return _resolve_soul_path().read_text(encoding="utf-8")


QUERY_TRANSFORM_TEMPLATE = """\
Eres un transformador de queries para un pipeline RAG. Toma la última pregunta
del usuario en la conversación y reescríbela como una consulta autónoma,
clara y específica, en español. Si la última intervención no contiene una
pregunta, responde exactamente: NOT_APPLICABLE.

Conversación:
{conversation}

Query reescrita:"""


INTENT_CLASSIFIER_TEMPLATE = """\
Clasifica la última intervención del usuario en UNA de estas categorías:

- SMALLTALK: saludos, despedidas, agradecimientos, cortesía, preguntas sobre
  el propio asistente ("¿quién eres?", "¿qué puedes hacer?"), o mensajes
  conversacionales sin contenido informativo (ej. "hola", "buenas", "gracias",
  "adiós", "ok", "perfecto").
- OUT_OF_SCOPE: preguntas que NO son sobre documentos corporativos de
  ZonaConocimiento (políticas, procedimientos, manuales, contratos, hojas de
  cálculo internos). Ejemplos fuera de scope: matemáticas/programación
  generales, cultura general, noticias, opiniones políticas, recetas, chistes,
  consejos personales, traducciones, etc.
- DOMAIN: pregunta plausiblemente respondible con documentos corporativos
  internos (políticas, normas, procedimientos, manuales, contratos, datos
  operativos de la empresa).

Conversación:
{conversation}

Responde EXCLUSIVAMENTE con una de estas tres palabras, sin explicación:
SMALLTALK | OUT_OF_SCOPE | DOMAIN

Clasificación:"""


VERIFIER_TEMPLATE = """\
Dado el siguiente contexto recuperado y la respuesta generada, indica si CADA
afirmación de la respuesta está sustentada en el contexto. Devuelve JSON:
{{"grounded": bool, "unsupported_claims": [str]}}

Contexto:
{context}

Respuesta:
{answer}"""
