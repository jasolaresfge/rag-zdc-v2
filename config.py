"""
Carga y validación centralizada de configuración.

Toda variable de entorno debe consumirse desde `settings`, nunca con
`os.getenv()` directo en el código de negocio. Falla rápido al arrancar
si falta alguna variable crítica.
"""
from functools import lru_cache
from typing import List, Literal, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


Environment = Literal["development", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------- LLM ----------
    openai_api_key: str
    openai_model: str = "gpt-4o"
    openai_model_fast: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-large"

    # ---------- ColiVara ----------
    colivara_api_key: str
    colivara_base_url: str = "https://api.colivara.com"
    colivara_collection: str = "zdc_default"

    # ---------- SQL Server ----------
    sql_server_host: str
    sql_server_port: int = 1433
    sql_server_database: str
    sql_server_user: str
    sql_server_password: str
    sql_server_driver: str = "ODBC Driver 17 for SQL Server"

    sql_pool_size: int = 5
    sql_pool_max_overflow: int = 10
    sql_pool_timeout: int = 30
    sql_pool_recycle: int = 1800

    # ---------- AWS S3 ----------
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_region: str = "us-east-1"

    # ---------- Vector store (ChromaDB, embebido) ----------
    # Rutas por entorno: la efectiva se resuelve vía `chroma_persist_path`
    # según `app_env`. Si se define `CHROMA_PERSIST_PATH` directamente,
    # ese valor tiene prioridad (override explícito).
    chroma_persist_path_override: Optional[str] = Field(
        default=None, alias="CHROMA_PERSIST_PATH"
    )
    chroma_persist_path_development: str = "./chroma_data"
    chroma_persist_path_production: str = (
        "/home/usrinnofg-pmp/projects/python/zdc-ragv2/chroma_data"
    )
    chroma_collection: str = "zdc_chunks"

    # ---------- Sources ----------
    local_directories: List[str] = Field(default_factory=list)
    s3_bucket_query: str = (
        "SELECT bucket, prefix FROM zdc_s3_sources WHERE active = 1"
    )

    # ---------- Auth (compat) ----------
    shared_secret: Optional[str] = None
    jwt_public_key: Optional[str] = None
    jwt_algorithm: str = "ES256"
    jwt_issuer: str = "ZDC"
    jwt_audience: str = "ZDC"

    # ---------- API Auth ----------
    api_key: str

    # ---------- App ----------
    app_env: Environment = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"

    # ---------- Soul prompt ----------
    soul_file: str = "soul.md"

    chunk_size: int = 1000
    chunk_overlap: int = 200
    retrieval_top_k: int = 8
    rerank_top_k: int = 4

    @field_validator("local_directories", mode="before")
    @classmethod
    def _split_dirs(cls, v):
        if isinstance(v, str):
            return [p.strip() for p in v.split(",") if p.strip()]
        return v or []

    @property
    def chroma_persist_path(self) -> str:
        if self.chroma_persist_path_override:
            return self.chroma_persist_path_override
        if self.app_env == "production":
            return self.chroma_persist_path_production
        return self.chroma_persist_path_development

    @property
    def sql_odbc_connection_string(self) -> str:
        return (
            f"DRIVER={{{self.sql_server_driver}}};"
            f"SERVER={self.sql_server_host},{self.sql_server_port};"
            f"DATABASE={self.sql_server_database};"
            f"UID={self.sql_server_user};"
            f"PWD={self.sql_server_password};"
            "TrustServerCertificate=yes;"
        )


@lru_cache(maxsize=1)
def _load() -> Settings:
    return Settings()


settings: Settings = _load()
