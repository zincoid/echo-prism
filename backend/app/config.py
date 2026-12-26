"""Strongly-typed global application settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_REPO_DIR = _BACKEND_DIR.parent


class Settings(BaseSettings):
    """Application runtime settings loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=(_REPO_DIR / ".env", _BACKEND_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "EchoPrism"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    session_cookie_name: str = "echoprism_sid"
    session_ttl_seconds: int = Field(default=604800, ge=300)
    session_cookie_secure: bool = False

    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = ""

    database_url: str = "postgresql+asyncpg://echoprism:echoprism_dev_pwd@localhost:5432/echoprism"
    redis_url: str = "redis://localhost:6379/0"
    rabbitmq_url: str = "amqp://echoprism:echoprism_dev_pwd@localhost:5672/"

    mq_prefetch_count: int = Field(default=2, ge=1, le=32)
    mq_retry_delay_ms: int = Field(default=15000, ge=1000)
    mq_max_attempts: int = Field(default=3, ge=1, le=10)

    llm_base_url: str = "https://api.siliconflow.cn/v1"
    llm_api_key: str = ""
    llm_reasoning_model: str = "deepseek-ai/DeepSeek-V4.1-Flash"
    llm_fast_model: str = "Qwen/Qwen3-30B-A3B-Instruct-2507"
    llm_embedding_model: str = "Qwen/Qwen3-Embedding-0.6B"
    llm_embedding_dim: int = Field(default=1024, ge=64)
    llm_embedding_enabled: bool = True
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    llm_max_retries: int = Field(default=1, ge=0, le=6)

    rate_limit_user_per_minute: int = Field(default=10, ge=1)
    rate_limit_global_per_minute: int = Field(default=60, ge=1)
    max_upload_bytes: int = Field(default=10_485_760, ge=1024)

    agent_max_tool_steps: int = Field(default=8, ge=2, le=20)
    agent_max_critic_rounds: int = Field(default=2, ge=1, le=4)

    bilibili_cookie: str = ""
    bilibili_max_comments: int = Field(default=400, ge=20, le=2000)
    bilibili_request_delay_sec: float = Field(default=0.35, ge=0.0, le=5.0)

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings instance."""
    return Settings()
