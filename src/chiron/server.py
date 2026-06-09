"""Run the Chiron FastAPI server."""

from __future__ import annotations

import uvicorn

from .config import Settings


def main() -> None:
    settings = Settings.load(require_notion=False)
    uvicorn.run(
        "chiron.api:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


if __name__ == "__main__":
    main()
