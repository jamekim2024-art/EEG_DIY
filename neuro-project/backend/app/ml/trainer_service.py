"""Background training so the UI never blocks and the model improves on its own.

``start()`` runs ``train_and_select`` in a worker thread and exposes progress via
``status()``. ``request_auto_retrain()`` is called when a guided trial set
finishes: it retrains on every labeled recording, and the live inference engine
hot-reloads the new model file.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Optional

from backend.app.logging_setup import get_logger
from backend.app.ml.train import train_and_select

log = get_logger(__name__)


class TrainerService:
    def __init__(self, on_trained: Optional[Callable[[Dict], None]] = None) -> None:
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._pending_auto = False
        self.on_trained = on_trained
        self._status: Dict = {"state": "idle", "progress": 0.0, "message": "", "trigger": None}

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def status(self) -> Dict:
        with self._lock:
            return dict(self._status)

    def _set(self, **kw) -> None:
        with self._lock:
            self._status.update(kw)

    def start(
        self,
        session_ids: Optional[List[str]] = None,
        session_labels: Optional[Dict[str, str]] = None,
        allow_synthetic: bool = False,
        trigger: str = "manual",
    ) -> Dict:
        with self._lock:
            if self._thread and self._thread.is_alive():
                if trigger == "auto":
                    self._pending_auto = True  # run once more when the current job ends
                return dict(self._status)
            self._status = {
                "state": "running",
                "progress": 0.0,
                "message": "Starting",
                "trigger": trigger,
                "started_at": time.time(),
            }
            self._thread = threading.Thread(
                target=self._run,
                args=(session_ids, session_labels, allow_synthetic, trigger),
                daemon=True,
            )
            self._thread.start()
            return dict(self._status)

    def request_auto_retrain(self) -> None:
        self.start(trigger="auto")

    def _run(self, session_ids, session_labels, allow_synthetic, trigger) -> None:
        try:
            result = train_and_select(
                session_ids=session_ids,
                session_labels=session_labels,
                allow_synthetic=allow_synthetic,
                progress=lambda msg, frac: self._set(message=msg, progress=round(frac, 3)),
            )
            meta = result.get("metadata") or {}
            self._set(
                state="done",
                progress=1.0,
                message="Model updated",
                finished_at=time.time(),
                model_type=meta.get("model_type"),
                balanced_accuracy_cv=(meta.get("validation_metrics") or {}).get("balanced_accuracy_cv"),
                previous_balanced_accuracy_cv=meta.get("previous_balanced_accuracy_cv"),
                n_windows=meta.get("n_windows"),
            )
            if self.on_trained:
                self.on_trained(result)
        except Exception as exc:  # surfaced to the UI via status()
            log.warning("Training (%s) failed: %s", trigger, exc)
            self._set(state="error", message=str(exc), finished_at=time.time())
        finally:
            with self._lock:
                again = self._pending_auto
                self._pending_auto = False
            if again:
                self._thread = None
                self.start(trigger="auto")
