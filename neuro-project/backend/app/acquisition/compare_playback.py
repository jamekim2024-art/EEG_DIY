"""Background replay for split-screen compare (does not replace live source)."""

from __future__ import annotations

import csv
import threading
import time
from pathlib import Path
from typing import Dict, Optional

import numpy as np

from backend.app.config import RAW_DIR, config
from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.filters import preprocess_signal
from backend.app.ml.inference import InferenceEngine


class ComparePlaybackEngine:
    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._session_id: Optional[str] = None
        self._voltages: np.ndarray = np.array([], dtype=float)
        self._rate = config.sampling_rate
        self._participant = ""
        self._cursor = 0
        self._payload: Dict = {}
        self._inference = InferenceEngine()

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def load(self, session_id: str) -> None:
        csv_path = RAW_DIR / f"{session_id}.csv"
        meta_path = RAW_DIR / f"{session_id}.json"
        if not csv_path.exists():
            raise FileNotFoundError(session_id)
        volts: list[float] = []
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                volts.append(float(row["voltage"]))
        self._voltages = np.array(volts, dtype=float)
        self._session_id = session_id
        self._cursor = 0
        self._participant = session_id
        if meta_path.exists():
            import json

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self._rate = float(meta.get("sampling_rate", config.sampling_rate))
            self._participant = str(meta.get("participant_alias", session_id))

    def start(self, session_id: str) -> None:
        self.stop()
        self.load(session_id)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self._thread = None
        self._payload = {}

    def get_payload(self) -> Dict:
        return dict(self._payload)

    def _loop(self) -> None:
        window_s = max(config.window_seconds, 5.0)
        win_n = int(window_s * self._rate)
        step = max(1, int(self._rate / config.analysis_update_hz))
        while not self._stop.is_set():
            if self._voltages.size == 0:
                time.sleep(0.2)
                continue
            end = self._cursor + win_n
            if end > self._voltages.size:
                self._cursor = 0
                end = min(win_n, self._voltages.size)
            start = max(0, end - win_n)
            chunk = self._voltages[start:end]
            self._cursor += step
            artifact = detect_artifacts(chunk, lead_off=False)
            ts = int(time.time() * 1_000_000)
            payload = self._inference.predict_window(
                chunk, ts, artifact, lead_off=False, effective_hz=self._rate
            )
            n = chunk.size
            payload["waveform"] = {
                "raw": chunk.tolist(),
                "filtered": preprocess_signal(chunk, realtime=True).tolist(),
                "time_s": [i / self._rate for i in range(n)],
                "sample_rate": self._rate,
            }
            payload["participant"] = self._participant
            payload["session_id"] = self._session_id
            self._payload = payload
            time.sleep(1.0 / config.analysis_update_hz)