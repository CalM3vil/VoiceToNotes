from __future__ import annotations

from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VTN_", env_file=".env", extra="ignore")

    data_dir: Path = PROJECT_ROOT / "var"
    model: str = "large-v3-turbo"
    fast_model: str = "small"
    device: str = "cuda"
    compute_type: str = "float16"
    batch_size: int = 4
    model_cache_only: bool = False
    diarization_model_path: Path | None = None
    ollama_url: str = "http://127.0.0.1:11434"
    summary_model: str = "qwen3:1.7b"
    summary_timeout_seconds: int = 180
    max_upload_bytes: int = 500 * 1024 * 1024
    allowed_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    web_url: str = "http://127.0.0.1:5173"
    obsidian_vault: Path = Path.home() / "0_Workspace/2_Notes"
    obsidian_export_dir: Path = Path("1_Resources/语音转写")

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("obsidian_export_dir")
    @classmethod
    def relative_export_dir(cls, value: Path) -> Path:
        if value.is_absolute() or ".." in value.parts:
            raise ValueError("obsidian_export_dir must be a safe relative path")
        return value

    @model_validator(mode="after")
    def loopback_web_url(self) -> "Settings":
        from urllib.parse import urlparse
        parsed = urlparse(self.web_url)
        if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
            "127.0.0.1", "localhost", "::1"
        }:
            raise ValueError("web_url must use a loopback host")
        return self

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "voice-to-notes.sqlite3"

    def model_for_profile(self, profile: str) -> str:
        return self.fast_model if profile == "fast" else self.model
