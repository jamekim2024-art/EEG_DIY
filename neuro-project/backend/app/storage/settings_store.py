"""User settings that survive a backend restart (``data/settings.json``)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict

from backend.app.config import DATA_DIR
from backend.app.logging_setup import get_logger
from backend.app.participants import is_participant_code

log = get_logger(__name__)

DEFAULTS: Dict[str, Any] = {
    "enabled_bands": ["alpha", "beta", "delta", "gamma", "theta"],
    "participant_alias": "",
    "serial_port": None,
    "demo_mode": "alpha",
    "default_protocol": "all_states",
    "auto_retrain": True,
}


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (DATA_DIR / "settings.json")
        self._lock = threading.Lock()
        self._data: Dict[str, Any] = dict(DEFAULTS)
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            log.warning("Ignoring unreadable settings file %s", self.path, exc_info=True)
            return
        if isinstance(raw, dict):
            self._data.update({k: v for k, v in raw.items() if k in DEFAULTS})
            if not is_participant_code(self._data["participant_alias"]):
                self._data["participant_alias"] = ""  # older versions stored names here

    def get(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def update(self, changes: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            for k, v in changes.items():
                if k in DEFAULTS and v is not None:
                    self._data[k] = v
            snapshot = dict(self._data)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
                tmp.replace(self.path)
            except OSError:
                log.exception("Could not save settings to %s", self.path)
            return snapshot


settings_store = SettingsStore()
