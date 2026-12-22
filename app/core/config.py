from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _normalize_neon_postgres_url(value: str) -> str:
    url = value.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    if url.startswith("postgresql+psycopg://"):
        return url
    raise ValueError(
        "Only PostgreSQL / Neon URLs are supported "
        "(postgres://, postgresql://, or postgresql+psycopg://)."
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Twiggy Genie API"
    app_env: str = "development"
    debug: bool = False

    # Neon pooled connection string for runtime API traffic (requires sslmode=require)
    database_url: str
    # Optional Neon direct (non-pooler) URL recommended for Alembic migrations
    direct_database_url: str | None = None
    # Separate Neon branch/database for pytest only (optional in production containers)
    test_database_url: str | None = None

    # Connection pool tuned for Neon serverless scale-to-zero
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_recycle: int = 300

    access_token_expire_hours: int = 168
    eval_token_expire_hours: int = 24

    # V2 MCP / Order lifecycle / Confirmation rules
    order_stage_seconds: int = 60
    confirmation_expire_minutes: int = 5
    high_value_order_threshold: int = 2000

    cors_origins: str = "http://localhost:3000,http://localhost:8501"
    dataset_dir: Path = Path("data/dataset")

    @field_validator("database_url")
    @classmethod
    def normalize_required_postgres_url(cls, value: str) -> str:
        return _normalize_neon_postgres_url(value)

    @field_validator("direct_database_url", "test_database_url")
    @classmethod
    def normalize_optional_postgres_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _normalize_neon_postgres_url(value)

    @property
    def migration_database_url(self) -> str:
        return self.direct_database_url or self.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
