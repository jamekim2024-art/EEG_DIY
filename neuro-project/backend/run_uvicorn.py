"""Run API server with WebSocket settings tuned for the Vite dev proxy."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# npm start runs this file directly; ensure neuro-project root is on sys.path.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402


def main() -> None:
    port = int(os.environ.get("NEURO_API_PORT", "8000"))
    uvicorn.run(
        "backend.app.main:app",
        host="127.0.0.1",
        port=port,
        log_level=os.environ.get("NEURO_LOG_LEVEL", "info"),
        ws_ping_interval=None,
        ws_ping_timeout=None,
    )


if __name__ == "__main__":
    main()