"""Application configuration."""
from pathlib import Path
from typing import Annotated, List
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from pydantic import Field, field_validator


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore",
    )
    
    # Environment
    ENVIRONMENT: str = "development"
    
    # API Configuration
    API_V1_PREFIX: str = "/api/v1"
    API_TITLE: str = "Project Intelligence AI"
    API_VERSION: str = "1.0.0"
    
    # CORS
    CORS_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://localhost:3000",
    ]
    
    @field_validator("CORS_ORIGINS", mode="before")
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v
    
    # Supabase Configuration
    SUPABASE_URL: str
    SUPABASE_SERVICE_ROLE_KEY: str
    SUPABASE_ANON_KEY: str
    SUPABASE_JWKS_URL: str | None = None
    SUPABASE_AUTH_ISSUER: str | None = None
    
    # Ollama Configuration
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_CHAT_MODEL: str = "llama3.1:8b"
    OLLAMA_EMBEDDING_MODEL: str = "nomic-embed-text"
    
    # RAG Configuration
    FLASHRANK_RELEVANCE_CUTOFF: float = Field(
        default=0.5, 
        ge=0.0, 
        le=1.0, 
        description="FlashRank score threshold - adjust based on query performance"
    )
    RAG_MAX_CHUNKS_FOR_CONTEXT: int = Field(default=5, ge=1, le=20)
    RAG_CHAT_HISTORY_MESSAGES: int = Field(default=5, ge=0, le=50)
    RAG_CHUNKS_PER_PROJECT: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Max candidates per project for all_projects searches"
    )
    RAG_MAX_TOTAL_CANDIDATES: int = Field(
        default=50,
        ge=1,
        le=200,
        description="Total candidate cap across all projects before reranking"
    )
    RAG_PROJECT_CONCURRENCY: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Max concurrent project retrievals"
    )
    FLASHRANK_MODEL: str = "ms-marco-MiniLM-L-12-v2"
    
    # Search reranking (download the model first, see README)
    RERANK_ENABLED: bool = False
    RERANK_MODEL: str = "ms-marco-MiniLM-L-12-v2"
    RERANK_CACHE_DIR: str = str(
        Path(__file__).resolve().parents[2] / ".cache" / "flashrank"
    )
    
    # File Upload Configuration
    MAX_FILE_SIZE_MB: int = Field(default=50, gt=0)
    UPLOAD_RATE_LIMIT_PER_MINUTE: int = Field(default=10, ge=1)
    ALLOWED_EXTENSIONS: str = ".pdf,.docx,.txt,.md,.xlsx,.xls,.csv"
    DOCX_XLSX_MAX_EXPANDED_SIZE_MB: int = Field(default=200, gt=0)
    DOCX_XLSX_MAX_ENTRIES: int = Field(default=1000, gt=0)

    # Background ingestion worker
    MAX_EXTRACTED_TEXT_CHARS: int = Field(default=2_000_000, gt=0)
    INGESTION_PARSE_TIMEOUT_SECONDS: int = Field(default=120, gt=0)
    INGESTION_PARSE_MEMORY_MB: int = Field(default=2048, gt=0)
    
    @property
    def max_file_size_bytes(self) -> int:
        """Convert MB to bytes."""
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

    @property
    def max_archive_expanded_size_bytes(self) -> int:
        """Convert the Office archive expansion limit to bytes."""
        return self.DOCX_XLSX_MAX_EXPANDED_SIZE_MB * 1024 * 1024
    
    @property
    def allowed_extensions_list(self) -> List[str]:
        """Parse allowed extensions."""
        return [ext.strip() for ext in self.ALLOWED_EXTENSIONS.split(",")]
    
    # Redis Configuration
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # Logging
    LOG_LEVEL: str = "INFO"
    
# Required values are loaded from the backend .env; Pylance cannot infer them.
settings = Settings()  # pyright: ignore[reportCallIssue]