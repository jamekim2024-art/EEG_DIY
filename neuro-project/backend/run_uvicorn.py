"""Production entrypoint: ``python -m backend.run_uvicorn`` (from neuro-project/).

Serves the REST API, the ``/ws/live`` stream and — when ``frontend/dist`` exists —
the dashboard, all on one port. Configure with NEURO_* environment variables
(see README "Configuration").
"""

from __future__ import annotations

import sys
from pathlib import Path

# npm start runs this file directly; ensure neuro-project root is on sys.path.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

from backend.app.config import settings  # noqa: E402


def main() -> None:
    uvicorn.run(
        "backend.app.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        # The dashboard socket is long-lived and pushes every ~125 ms; protocol
        # pings only add spurious disconnects behind the Vite proxy.
        ws_ping_interval=None,
        ws_ping_timeout=None,
        timeout_graceful_shutdown=5,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
