"""Load local configuration without exposing secrets in log messages."""

from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    sqlite_path: Path
    api_base_url: str
    chroma_path: Path = PROJECT_ROOT / "runtime" / "chroma"
    manuals_dir: Path = PROJECT_ROOT / "data" / "manuals"


@dataclass(frozen=True)
class OpenAISettings:
    """Approved models, shared by future ingestion and query code.

    Exclude the secret from repr() so ordinary diagnostic output cannot print it.
    Retrieval/chunk settings are intentionally not selected in this class.
    """

    api_key: str = field(repr=False)
    embedding_model: str = "text-embedding-3-small"
    generation_model: str = "gpt-6.1-sol"
    router_model: str = "gpt-6-luna"


def load_openai_settings() -> OpenAISettings:
    """Require provider credentials only for provider-related commands.

    Login, SQLite tests and PDF previews continue to work without an API key.
    """
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key or key.lower() in {"your_api_key", "your_api_key_here", "changeme"}:
        raise ValueError("Add OPENAI_API_KEY to the project's .env file before using OpenAI.")
    embedding_model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip()
    generation_model = os.getenv("OPENAI_GENERATION_MODEL", "gpt-6.1-sol").strip()
    router_model = os.getenv("OPENAI_ROUTER_MODEL", "gpt-6-luna").strip()
    if not embedding_model or not generation_model or not router_model:
        raise ValueError("Set OPENAI_EMBEDDING_MODEL, OPENAI_GENERATION_MODEL and OPENAI_ROUTER_MODEL in .env.")
    return OpenAISettings(key, embedding_model, generation_model, router_model)


def load_settings() -> Settings:
    # Explicit OS environment values override .env, useful for tests and scripts.
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    path = Path(os.getenv("SQLITE_PATH", "runtime/application.sqlite3"))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    def project_path(name: str, default: str) -> Path:
        value = Path(os.getenv(name, default))
        return value if value.is_absolute() else PROJECT_ROOT / value

    return Settings(path, os.getenv("API_BASE_URL", "http://127.0.0.1:8000"),
                    project_path("CHROMA_PERSIST_DIR", "runtime/chroma"),
                    project_path("MANUALS_DIR", "data/manuals"))
