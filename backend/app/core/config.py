"""Application settings, loaded from environment variables (never hardcoded)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_prefix="DOCUMIND_", extra="ignore"
    )

    app_name: str = "DocuMind AI"
    app_version: str = "0.1.0"
    environment: Literal["local", "cloud"] = "local"
    log_level: str = "INFO"

    # CORS: comma-separated origins, e.g. "http://localhost:5173,https://app.vercel.app"
    cors_origins: str = "http://localhost:5173"

    # Storage
    data_dir: Path = ROOT_DIR / "data"

    # Upload limits. Memory and indexing time depend on how much *text* a file holds, not on
    # its size in MB, so text is capped separately (passages are the chunks that get embedded).
    max_upload_mb: int = Field(default=50, ge=1, le=200)
    max_files_per_session: int = Field(default=5, ge=1)
    allowed_extensions: tuple[str, ...] = (".pdf", ".txt", ".md")
    # Sized for a 512 MB / 0.25 vCPU free tier, measured end to end in those limits: ~8
    # passages/s, so 10,000 passages (~2,000 typical pages) take ~20 min and peak ~280 MB.
    max_pdf_pages: int = Field(default=2000, ge=1)
    max_passages_per_document: int = Field(default=10000, ge=1)
    max_passages_per_session: int = Field(default=15000, ge=1)
    # Indexes of other sessions are unloaded (least recently used first) beyond this many
    # passages in memory; they reload from disk on the next request.
    max_passages_in_memory: int = Field(default=20000, ge=1)
    # Index uploads in a background worker (one at a time) and report progress, so a large
    # file never depends on a proxy's request timeout. Tests switch this off.
    background_indexing: bool = True

    # Chunking defaults
    default_chunk_strategy: Literal["fixed", "overlap", "sentence"] = "sentence"
    default_chunk_size: int = Field(default=800, ge=100, le=4000)
    default_chunk_overlap: int = Field(default=120, ge=0)

    # Embeddings: all-MiniLM-L6-v2 runs through ONNX Runtime (8-bit) by default, which needs
    # ~215 MB with the model loaded instead of ~830 MB with PyTorch. "sentence-transformers"
    # uses PyTorch instead (pip install -r requirements-torch.txt).
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_backend: Literal["onnx", "sentence-transformers"] = "onnx"
    # File in the model repo; empty picks the official 8-bit file for this CPU (ARM64 or x86).
    embedding_onnx_file: str = ""
    # Small batches keep the attention buffers small (32 x 256 tokens needs ~100 MB per layer).
    embedding_batch_size: int = Field(default=8, ge=1, le=256)
    # ONNX Runtime threads; 0 = one per core. Unset: 1 in cloud mode (fractional-vCPU free
    # tiers, where more threads only fight over the quota), all cores locally.
    embedding_threads: int | None = Field(default=None, ge=0, le=64)

    # Retrieval / RAG defaults
    default_top_k: int = Field(default=5, ge=1, le=20)
    default_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    max_context_chars: int = Field(default=12000, ge=1000)
    max_history_messages: int = Field(default=6, ge=0, le=20)

    # LLM providers (secrets stay server-side)
    default_provider: Literal["ollama", "gemini"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"  # free tier; see AI Studio for your key
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    ollama_timeout_s: float = Field(default=120.0, gt=0)
    gemini_timeout_s: float = Field(default=60.0, gt=0)
    # Let clients choose a model per request. Unset means on in local mode and off in cloud
    # mode, so visitors to a public demo cannot point the server's key at another model.
    allow_model_selection: bool | None = None
    # Let users paste their own Gemini key in the UI. It is sent per request in the
    # X-Gemini-Key header, used for that request only, and never stored or logged.
    allow_user_api_keys: bool = True

    @field_validator("log_level")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()

    @property
    def effective_default_provider(self) -> str:
        """Cloud mode never uses Ollama, whatever DEFAULT_PROVIDER says."""
        return "gemini" if self.environment == "cloud" else self.default_provider

    @property
    def server_gemini_key(self) -> str | None:
        """The server's own Gemini key, or None when unset or empty."""
        key = self.gemini_api_key.get_secret_value().strip() if self.gemini_api_key else ""
        return key or None

    @property
    def effective_embedding_threads(self) -> int:
        if self.embedding_threads is None:
            return 1 if self.environment == "cloud" else 0
        return self.embedding_threads

    @property
    def model_selection_enabled(self) -> bool:
        if self.allow_model_selection is None:
            return self.environment == "local"
        return self.allow_model_selection

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "indexes"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"


@lru_cache
def get_settings() -> Settings:
    return Settings()
