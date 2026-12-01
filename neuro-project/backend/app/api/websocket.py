"""WebSocket live streaming."""

from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.config import config
from backend.app.logging_setup import get_logger
from backend.app.service import runtime

router = APIRouter()
log = get_logger(__name__)

SAFETY_NOTE = "Educational research prototype. Not a medical device."


def _build_message() -> str:
    return json.dumps(
        {
            "type": "live",
            "status": runtime.get_status(),
            "data": runtime.get_live_payload(),
            "safety_note": SAFETY_NOTE,
        },
        default=str,
    )


@router.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    await websocket.accept()
    interval = 1.0 / config.ui_update_hz
    last_error_log = 0.0
    try:
        while True:
            try:
                msg = _build_message()
            except Exception:
                # A transient runtime error must not kill every open dashboard.
                now = time.time()
                if now - last_error_log > 10.0:
                    last_error_log = now
                    log.warning("Could not build live message", exc_info=True)
                await asyncio.sleep(interval)
                continue
            try:
                await websocket.send_text(msg)
            except (WebSocketDisconnect, RuntimeError, OSError):
                break
            await asyncio.sleep(interval)
    except WebSocketDisconnect:
        return
