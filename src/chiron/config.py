"""Configuration loading and validation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv


def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.getenv(name, default)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the CLI and agent."""

    notion_api_key: Optional[str]
    notion_database_id: Optional[str]
    openai_api_key: Optional[str]
    openai_model: str = "deepseek-v4-pro"
    openai_base_url: Optional[str] = None
    notion_version: str = "2022-06-28"
    mastery_threshold: float = 0.70
    database_url: Optional[str] = None
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    disable_notion: bool = False
    mock_llm: bool = False

    @classmethod
    def load(
        cls,
        env_path: str | Path = ".env",
        *,
        require_notion: bool = True,
        mock_llm: Optional[bool] = None,
    ) -> "Settings":
        path = Path(env_path)
        load_dotenv(dotenv_path=path if path.exists() else None, override=True)

        resolved_mock = _env_bool("CHIRON_MOCK_LLM", False) if mock_llm is None else mock_llm
        settings = cls(
            notion_api_key=_env("NOTION_API_KEY"),
            notion_database_id=_env("NOTION_CHECKPOINT_DB_ID"),
            openai_api_key=_env("DEEPSEEK_API_KEY") or _env("OPENAI_API_KEY"),
            openai_model=_env("CHIRON_LLM_MODEL") or _env("DEEPSEEK_MODEL") or _env("OPENAI_MODEL") or "deepseek-v4-pro",
            openai_base_url=_env("CHIRON_LLM_BASE_URL") or _env("OPENAI_BASE_URL") or _env("DEEPSEEK_BASE_URL"),
            mastery_threshold=float(_env("CHIRON_MASTERY_THRESHOLD", "0.70") or "0.70"),
            database_url=_env("CHIRON_DATABASE_URL") or _env("DATABASE_URL"),
            api_host=_env("CHIRON_API_HOST", "127.0.0.1") or "127.0.0.1",
            api_port=int(_env("CHIRON_API_PORT", "8000") or "8000"),
            disable_notion=_env_bool("CHIRON_DISABLE_NOTION", False),
            mock_llm=resolved_mock,
        )
        if settings.openai_base_url is None and settings.openai_model.lower().startswith("deepseek"):
            object.__setattr__(settings, "openai_base_url", "https://api.deepseek.com")
        if require_notion:
            settings.require_notion()
        return settings

    def require_notion(self) -> None:
        missing = []
        if not self.notion_api_key:
            missing.append("NOTION_API_KEY")
        if not self.notion_database_id:
            missing.append("NOTION_CHECKPOINT_DB_ID")
        if missing:
            joined = ", ".join(missing)
            raise ValueError(f"Missing required Notion environment variables: {joined}")

    def with_mock_llm(self, value: bool) -> "Settings":
        return Settings(
            notion_api_key=self.notion_api_key,
            notion_database_id=self.notion_database_id,
            openai_api_key=self.openai_api_key,
            openai_model=self.openai_model,
            openai_base_url=self.openai_base_url,
            notion_version=self.notion_version,
            mastery_threshold=self.mastery_threshold,
            database_url=self.database_url,
            api_host=self.api_host,
            api_port=self.api_port,
            disable_notion=self.disable_notion,
            mock_llm=value,
        )
