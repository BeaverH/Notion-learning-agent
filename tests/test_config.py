from pathlib import Path

from chiron.config import Settings


def test_default_llm_config_uses_deepseek(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "\n".join(
            [
                "OPENAI_API_KEY=sk-test",
                "NOTION_API_KEY=ntn-test",
                "NOTION_CHECKPOINT_DB_ID=db-test",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings.load(env_path, require_notion=True, mock_llm=False)

    assert settings.openai_model == "deepseek-v4-pro"
    assert settings.openai_base_url == "https://api.deepseek.com"
    assert settings.openai_api_key == "sk-test"
