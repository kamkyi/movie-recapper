"""App settings, read from environment variables and the repo's .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]  # movie-recapper/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # LLM providers. Any subset may be set; see recapper.llm.registry.
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_api_keys: SecretStr | None = None  # optional comma-separated or JSON list for free-tier rotation
    did_api_key: SecretStr | None = None
    # Free stock video for B-roll (see recapper.services.stock).
    pexels_api_key: SecretStr | None = None
    pixabay_api_key: SecretStr | None = None
    ollama_host: str = "http://127.0.0.1:11434"
    llm_provider: str = "auto"
    llm_priority: str = "claude,openai,gemini,ollama"
    claude_model: str = "claude-opus-5-5"
    openai_model: str = "gpt-4.1"
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_tts_model: str = "gemini-3.8-flash-tts"      # the narrator; the -lite voice does not list Burmese
    ollama_model: str = "llama3.2:3b"

    recap_port: int = 8765
    recap_data_dir: Path = Path("./data")
    recap_models_dir: Path = Path("./models")
    whisper_cli: str = "whisper-cli"
    recap_lip_sync_executable: str = ""

    @property
    def data_dir(self) -> Path:
        return _abs(self.recap_data_dir)

    @property
    def models_dir(self) -> Path:
        return _abs(self.recap_models_dir)


def _abs(p: Path) -> Path:
    return p if p.is_absolute() else (ROOT / p).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
