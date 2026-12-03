"""Background replay for split-screen compare (does not replace live source)."""

from __future__ import annotations

import csv
import threading
import time
from typing import Dict, Optional

import numpy as np

from backend.app.config import config
from backend.app.storage.session_paths import session_csv_path, session_meta_path
from backend.app.ml.inference import InferenceEngine
from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.waveform_display import build_display_waveform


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
        csv_path = session_csv_path(session_id)
        meta_path = session_meta_path(session_id)
        if not csv_path.exists():
            raise FileNotFoundError(f"Session not found: {csv_path.name}")
        volts: list[float] = []
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                volts.append(float(row["voltage"]))
        if not volts:
            raise ValueError(f"Session {session_id} has no voltage rows in CSV")
        self._voltages = np.array(volts, dtype=float)
        self._session_id = session_id
        self._cursor = 0
        self._participant = session_id
        if meta_path.exists():
            import json

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self._rate = float(meta.get("sampling_rate", config.sampling_rate))
            self._participant = str(meta.get("participant_alias", session_id))

    def start(self, session_id: str) -> Dict:
        self.stop()
        self.load(session_id)
        self._stop.clear()
        self._build_payload_at(self._cursor)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return dict(self._payload)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self._thread = None
        self._payload = {}

    def get_payload(self) -> Dict:
        return dict(self._payload)

    def _window_seconds(self) -> float:
        avail = self._voltages.size / max(self._rate, 1.0)
        return min(max(config.window_seconds, 2.0), max(2.0, min(8.0, avail)))

    def _window_chunk(self, cursor: int) -> np.ndarray:
        window_s = self._window_seconds()
        win_n = max(int(window_s * self._rate), 64)
        if self._voltages.size == 0:
            return np.array([], dtype=float)
        end = min(cursor + win_n, self._voltages.size)
        start = max(0, end - win_n)
        return self._voltages[start:end]

    def _build_payload_at(self, cursor: int) -> None:
        chunk = self._window_chunk(cursor)
        if chunk.size == 0:
            self._payload = {}
            return
        artifact = detect_artifacts(chunk, lead_off=False, fs=self._rate)
        ts = int(time.time() * 1_000_000)
        payload = self._inference.predict_window(
            chunk, ts, artifact, lead_off=False, effective_hz=self._rate
        )
        payload.pop("waveform", None)
        payload["waveform"] = build_display_waveform(
            chunk,
            seconds=min(config.ui_waveform_seconds, chunk.size / self._rate),
            max_points=config.ui_waveform_max_points,
        )
        payload["participant"] = self._participant
        payload["session_id"] = self._session_id
        self._payload = payload

    def _loop(self) -> None:
        step = max(1, int(self._rate / config.analysis_update_hz))
        while not self._stop.is_set():
            if self._voltages.size == 0:
                time.sleep(0.2)
                continue
            if self._cursor + int(self._window_seconds() * self._rate) > self._voltages.size:
                self._cursor = 0
            self._build_payload_at(self._cursor)
            self._cursor += step
            time.sleep(1.0 / config.analysis_update_hz)