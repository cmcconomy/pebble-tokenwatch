"""`python -m tokenwatch` → run the FastAPI app with uvicorn."""
from __future__ import annotations

import logging

import uvicorn

from tokenwatch.config import load_config
from tokenwatch.server import build_app


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = load_config()
    app = build_app(config)
    uvicorn.run(
        app,
        host=config.server.bind,
        port=config.server.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
