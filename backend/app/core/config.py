import os
from functools import lru_cache
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    # App
    APP_NAME: str = "Lost & Found Agentic Negotiation System"
    DEBUG: bool = Field(default=False, alias="DEBUG")
    API_V1_PREFIX: str = "/api/v1"

    # Database
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/lostfound",
        alias="DATABASE_URL"
    )
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        alias="REDIS_URL"
    )

    # Security
    SECRET_KEY: str = Field(
        default="dev-secret-change-in-production",
        alias="SECRET_KEY"
    )
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # AI/LLM
    OPENAI_API_KEY: str = Field(default="", alias="OPENAI_API_KEY")
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_TEMPERATURE: float = 0.1

    # Vector Search
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    VECTOR_DIMENSION: int = 384

    # Policy Engine
    OPA_URL: str = Field(default="http://localhost:8181", alias="OPA_URL")
    POLICY_BUNDLE_PATH: str = "./app/policies"

    # Credentials
    DID_RESOLVER_URL: str = Field(default="https://resolver.didkit.io", alias="DID_RESOLVER_URL")

    # External Services
    COURIER_API_URL: str = Field(default="", alias="COURIER_API_URL")
    COURIER_API_KEY: str = Field(default="", alias="COURIER_API_KEY")

    # File Upload
    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 10MB
    UPLOAD_DIR: str = "./uploads"

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()