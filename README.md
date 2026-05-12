# ZDC RAG Agent

Agente RAG multi-formato para **ZonaConocimiento (ZDC)**. Reemplaza el chatbot
ColiVara existente, manteniendo ColiVara como componente de búsqueda visual y
añadiendo búsqueda semántica textual sobre ChromaDB embebido.

## Estado del proyecto

> **Iteración 1 — esqueleto.** Estructura, interfaces, contratos y configuración
> listos. Implementación de loaders, ingestion, agente y tools pendiente
> de iteraciones siguientes.

| Capa | Estado |
|------|--------|
| Estructura del proyecto | Listo |
| `config.py` + `.env.example` | Listo |
| `soul.md` | Listo (v0.1.0) |
| Esquemas API + routes | Listo (devuelven 501 hasta tener impl) |
| Interfaces (loaders, sources, vector_store) | Listo |
| Implementaciones concretas | Pendiente |

## Arquitectura

Patrón **AI Harness**:

```
api/        → FastAPI (capa Agent, lo que el cliente consume)
agents/     → RagAgent (orquesta tools + LLM)
harness/    → planner, context_engine, verifier, memory
tools/      → vector_search, colivara_search, sql_search
ingestion/  → orchestrator + loaders + chunker + embedder
sources/    → filesystem, s3 (descubrimiento)
storage/    → vector_store (ChromaDB), sql_client
```

Decisiones clave:

- **Vector store**: ChromaDB embebido. Persiste a disco en `CHROMA_PERSIST_PATH`,
  no requiere servicio externo. Para escalar más allá de unos cientos de miles
  de chunks se puede migrar a Qdrant/pgvector cambiando solo `storage/vector_store.py`.
- **Embeddings**: `text-embedding-3-large` (3072 dim). Cambiable vía env.
- **Permisos**: filtrado por `Usuario` / `CompanyOwners` en metadata del vector
  store, replicando el contrato de ColiVara existente.

## Setup

```bash
python3.10 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# editar .env con credenciales reales
```

### Ejecutar

```bash
python main.py
# o
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### Tests

```bash
pytest -v
```

## Endpoints

| Método | Path      | Descripción |
|--------|-----------|-------------|
| GET    | /health   | Estado de dependencias externas |
| POST   | /chat     | Query al agente RAG |
| POST   | /ingest   | Dispara indexación (full o incremental) |

OpenAPI auto-generada en `/docs`.

## Compatibilidad con la referencia

El proyecto referencia (`colivara/desdeserver/zdc_rag/`) expone endpoints
`/rag_answer`, `/sync_document`, `/check_fileuuids`, `*_by_fileuuid`. Esta
versión los reemplaza por contratos más limpios (`/chat`, `/ingest`).

**TODO en próximas iteraciones**: shims de compatibilidad para clientes que
aún consuman los endpoints viejos:

- `/rag_answer` → wrapper sobre `/chat` que mantiene streaming + bloque HTML de
  referencias con `<click-file>`.
- `*_by_fileuuid` → operaciones de mantenimiento sobre el vector store.

## Roadmap

1. **Esqueleto** ← (estás aquí)
2. **Storage**: implementar `ChromaVectorStore` + `SqlClient` + healthchecks.
3. **Ingestion**: loaders concretos (PDF, DOCX, Excel, Image) + chunker + embedder.
4. **Sources**: `FilesystemSource` + `S3Source` con detección de cambios por MD5.
5. **Tools**: `vector_search`, `colivara_search`, `sql_search`.
6. **Agent**: `RagAgent` con Agno + soul.md + planner + verifier.
7. **Compat shims**: `/rag_answer` streaming.
8. **Performance**: paralelismo en ingesta, caching, observabilidad.
# rag-zdc-v2
# rag-zdc-v2
# rag-zdc-v2
