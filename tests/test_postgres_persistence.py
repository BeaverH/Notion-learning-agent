import os

import pytest

from chiron.config import Settings
from chiron.persistence import build_persistence


@pytest.mark.skipif(not os.getenv("CHIRON_DATABASE_URL"), reason="CHIRON_DATABASE_URL is not configured")
def test_postgres_persistence_can_initialize_when_configured() -> None:
    settings = Settings(
        notion_api_key=None,
        notion_database_id=None,
        openai_api_key=None,
        database_url=os.environ["CHIRON_DATABASE_URL"],
        mock_llm=True,
    )

    bundle = build_persistence(settings)

    assert bundle.backend == "postgres"
