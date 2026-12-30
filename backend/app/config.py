"""Application configuration using pydantic-settings."""

import secrets
from functools import lru_cache
from typing import List

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Values that have been published in this repository and must never protect a deployment.
_PUBLIC_SECRETS = {"", "dev-secret-change-me", "super-secret-key-change-me"}
_LOCAL_ENVS = {"development", "dev", "local", "test"}


class Settings(BaseSettings):
    """All application settings, loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ───────────────────────────────────────────────
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: List[str] = ["http://localhost:5173"]
    allowed_hosts: List[str] = ["localhost", "127.0.0.1", "[::1]"]

    # ── Request limits ────────────────────────────────────
    max_body_bytes: int = Field(default=16 * 1024 * 1024, gt=0)
    analyze_rate_per_minute: int = Field(default=30, gt=0)
    auth_rate_per_minute: int = Field(default=10, gt=0)
    report_rate_per_minute: int = Field(default=10, gt=0)

    # ── MongoDB ───────────────────────────────────────────
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "darkpattern"

    # ── Redis / Celery ────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ── Pinecone ──────────────────────────────────────────
    pinecone_api_key: str = ""
    pinecone_environment: str = "us-east-1-aws"
    pinecone_index: str = "darkpattern-clauses"

    # ── ChromaDB (local fallback) ─────────────────────────
    use_local_vector_db: bool = True
    chroma_persist_dir: str = "./chroma_db"

    # ── AWS S3 ────────────────────────────────────────────
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "us-east-1"
    s3_bucket: str = "darkpattern-screenshots"

    # ── Local storage fallback ────────────────────────────
    use_local_storage: bool = True
    local_storage_dir: str = "./local_storage"

    # ── ML Model paths ────────────────────────────────────
    nlp_model_path: str = "../ml/weights/nlp_model"
    cv_model_path: str = "../ml/weights/cv_model"

    # ── Screenshot analysis ───────────────────────────────
    # Off because the current image model scores no better than chance.
    # Turn on only after retraining it and checking ml/cv/evaluate.py.
    cv_enabled: bool = False

    # ── Score fusion ──────────────────────────────────────
    nlp_weight: float = Field(default=0.6, ge=0.0, le=1.0)
    cv_weight: float = Field(default=0.4, ge=0.0, le=1.0)

    # ── Auth ──────────────────────────────────────────────
    # An empty admin key disables the admin endpoints.
    admin_api_key: str = ""
    jwt_secret: str = ""

    @property
    def is_local(self) -> bool:
        """Return True when running on a developer machine or in tests."""
        return self.app_env.strip().lower() in _LOCAL_ENVS

    @model_validator(mode="after")
    def _check_secrets(self) -> "Settings":
        """Refuse weak secrets when deployed; use a throwaway JWT secret locally."""
        if self.is_local:
            if self.jwt_secret in _PUBLIC_SECRETS:
                self.jwt_secret = secrets.token_urlsafe(48)
            return self
        if self.jwt_secret in _PUBLIC_SECRETS or len(self.jwt_secret) < 32:
            raise ValueError("JWT_SECRET must be a private value of at least 32 characters")
        if self.admin_api_key in _PUBLIC_SECRETS or len(self.admin_api_key) < 24:
            raise ValueError("ADMIN_API_KEY must be a private value of at least 24 characters")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings singleton."""
    return Settings()
