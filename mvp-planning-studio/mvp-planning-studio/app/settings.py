from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


_ENV_FILE_LOADED = False


def _load_env_file(env_file: Path) -> None:
    global _ENV_FILE_LOADED
    if _ENV_FILE_LOADED or not env_file.exists():
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

    _ENV_FILE_LOADED = True


@dataclass(slots=True)
class Settings:
    app_title: str = "MVP Planning Studio"
    app_slug: str = "mvp-planning-studio"
    port: int = 8000
    data_dir: Path = Path("./data")
    db_path: Path | None = None
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    provider_timeout_seconds: int = 20

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        self.db_path = Path(self.db_path) if self.db_path else self.data_dir / f"{self.app_slug.replace('-', '_')}.db"

    @property
    def provider_enabled(self) -> bool:
        return bool(self.openai_api_key.strip())

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        _load_env_file(env_file or Path(".env"))
        app_slug = os.getenv("APP_SLUG", "mvp-planning-studio")
        data_dir = Path(os.getenv("APP_DATA_DIR", "./data"))
        db_path_value = os.getenv("APP_DB_PATH")
        return cls(
            app_title=os.getenv("APP_TITLE", "MVP Planning Studio"),
            app_slug=app_slug,
            port=int(os.getenv("PORT", "8000")),
            data_dir=data_dir,
            db_path=Path(db_path_value) if db_path_value else None,
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            provider_timeout_seconds=int(os.getenv("PROVIDER_TIMEOUT_SECONDS", "20")),
        )


settings = Settings.from_env()
