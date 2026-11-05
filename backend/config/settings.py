"""
Typed application settings, loaded from environment variables / .env file.

Note: this file lives in backend/config/ (outside the medrag src package),
so it's imported relative to the backend/ folder, e.g. when running scripts
from backend/scripts/:
    from config.settings import settings
    settings.openai_api_key
"""

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import Optional
from typing import List
from pathlib import Path

# Resolve .env relative to this file's location (backend/config/settings.py),
# not the current working directory — so it works whether you run scripts
# from the project root, from backend/, or from backend/scripts/.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    generation_reasoning_effort: str = Field(default="low", pattern="^(none|low|medium|high|xhigh|max)$", alias="GENERATION_REASONING_EFFORT")
    rerank_backend: str = Field(default="onnx", pattern="^(onnx|torch)$", alias="RERANK_BACKEND")
    rerank_threads: int = Field(default=4, ge=1, le=32, alias="RERANK_THREADS")
    auth_cookie_secure: bool = Field(default=False, alias="AUTH_COOKIE_SECURE")
    cors_origins: List[str] = Field(default=["http://localhost:8501", "http://127.0.0.1:8501", "http://localhost:8502", "http://127.0.0.1:8502"], alias="CORS_ORIGINS")
    retrieval_warmup: bool = Field(default=True, alias="RETRIEVAL_WARMUP")
    auth_required: bool = Field(default=True, alias="AUTH_REQUIRED")
    auth_token_hours: int = Field(default=24, ge=1, le=168, alias="AUTH_TOKEN_HOURS")
    # --- OpenAI ---
    openai_api_key: str = Field(..., alias="OPENAI_API_KEY")

    # --- PubMed E-utilities ---
    pubmed_email: str = Field(..., alias="PUBMED_EMAIL")
    ncbi_api_key: Optional[str] = Field(default=None, alias="NCBI_API_KEY")

    # --- OpenFDA (optional — raises rate limits, not required) ---
    openfda_api_key: Optional[str] = Field(default=None, alias="OPENFDA_API_KEY")

    # --- Qdrant (not required until Phase 9) ---
    qdrant_url: Optional[str] = Field(default=None, alias="QDRANT_URL")

    qdrant_api_key: Optional[str] = Field(default=None, alias="QDRANT_API_KEY")

    # --- Neo4j (not required until Phase 14) ---
    neo4j_uri: Optional[str] = Field(default=None, alias="NEO4J_URI")
    neo4j_user: Optional[str] = Field(default=None, alias="NEO4J_USER")
    neo4j_password: Optional[str] = Field(default=None, alias="NEO4J_PASSWORD")

    # --- PostgreSQL (not required until Phase 17) ---
    postgres_host: Optional[str] = Field(default=None, alias="POSTGRES_HOST")
    postgres_port: Optional[int] = Field(default=None, alias="POSTGRES_PORT")
    postgres_db: Optional[str] = Field(default=None, alias="POSTGRES_DB")
    postgres_user: Optional[str] = Field(default=None, alias="POSTGRES_USER")
    postgres_password: Optional[str] = Field(default=None, alias="POSTGRES_PASSWORD")

    # --- Weights & Biases (optional) ---
    wandb_api_key: Optional[str] = Field(default=None, alias="WANDB_API_KEY")

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        populate_by_name=True,
        extra="ignore",
    )


# Singleton instance imported throughout the app
settings = Settings()
