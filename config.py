from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Server configuration
    PORT: int = 8001
    HOST: str = "0.0.0.0"

    # AgentRouter / LLM Gateway configuration
    AGENTROUTER_BASE_URL: str = "https://agentrouter.org/v1"
    AGENTROUTER_API_KEY: str = ""
    AGENTROUTER_USER_AGENT: str = "claude-cli/2.1.158 (external, sdk-cli)"
    AGENTROUTER_APP_HEADER: str = "cli"

    # Working Model Tiers
    MODEL_FAST: str = "gpt-5.6-sol"
    MODEL_STANDARD: str = "gpt-6-astra"
    MODEL_REASONING: str = "gpt-6.1-sol"
    # Dedicated free/lightweight model for FAST path only (must differ from STANDARD/REASONING)
    MODEL_FAST_FREE: str = "llama-3.1-8b-instant"

    # External Integrations
    CORE_API_URL: str = "http://localhost:8000"
    DATABASE_URL: Optional[str] = "postgresql://postgres:postgres@localhost:5432/bms"
    REDIS_URL: Optional[str] = "redis://localhost:6379/0"

    # Timeouts & Limits
    REQUEST_TIMEOUT_SECONDS: float = 60.0
    MAX_TOKENS_DEFAULT: int = 1024


settings = Settings()
