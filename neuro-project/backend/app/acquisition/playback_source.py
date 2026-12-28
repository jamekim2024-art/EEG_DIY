"""Replay a recorded session CSV as a live signal source."""

from __future__ import annotations

import csv
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional

from backend.app.acquisition.base_source import BaseSignalSource
from backend.app.acquisition.parser import Sample
from backend.app.acquisition.sample_buffer import SampleBuffer
from backend.app.acquisition.signal_source import MIXED, PLAYBACK, UNKNOWN
from backend.app.config import RAW_DIR, config


class FilePlaybackSource(BaseSignalSource):
    def __init__(
        self,
        session_id: str,
        buffer: Optional[SampleBuffer] = None,
        on_sample: Optional[Callable[[Sample], None]] = None,
    ) -> None:
        self.session_id = session_id
        self.buffer = buffer or SampleBuffer()
        self.on_sample = on_sample
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._connected = False
        self._voltages: List[float] = []
        self._rate = config.sampling_rate
        self._participant = "unknown"
        self.recorded_source = UNKNOWN  # what the replayed file says it holds
        self._index = 0

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def ads_detected(self) -> bool:
        return True

    def load(self) -> None:
        csv_path = RAW_DIR / f"{self.session_id}.csv"
        meta_path = RAW_DIR / f"{self.session_id}.json"
        if not csv_path.exists():
            raise FileNotFoundError(f"Session CSV not found: {csv_path}")
        self._voltages = []
        found: set[str] = set()
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if "voltage" not in row:
                    raise ValueError(f"CSV missing voltage column: {csv_path}")
                self._voltages.append(float(row["voltage"]))
                found.add((row.get("source") or UNKNOWN).strip())
        if not self._voltages:
            raise ValueError(f"Session {self.session_id} CSV has no data rows")
        self.recorded_source = found.pop() if len(found) == 1 else MIXED
        if meta_path.exists():
            import json

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self._rate = float(meta.get("sampling_rate", config.sampling_rate))
            self._participant = str(meta.get("participant_alias", "unknown"))
        self._index = 0

    def start(self) -> None:
        if not self._voltages:
            self.load()
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._paused.clear()
        self._connected = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._paused.clear()
        if self._thread:
            self._thread.join(timeout=2.0)
        self._connected = False

    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()

    def seek_start(self) -> None:
        self._index = 0

    def read_sample(self) -> Optional[Sample]:
        recent = self.buffer.get_recent(0.01)
        return recent[-1] if recent else None

    def participant_alias(self) -> str:
        return self._participant

    @staticmethod
    def seed_buffer(
        buffer: SampleBuffer,
        voltages: List[float],
        rate: float,
        session_id: str,
        seconds: float = 8.0,
    ) -> int:
        """Pre-fill buffer so the UI has an immediate trace after load."""
        if not voltages:
            return 0
        n = min(len(voltages), int(seconds * rate))
        tail = voltages[-n:]
        samples: List[Sample] = []
        t0 = time.time() - len(tail) / rate
        for i, v in enumerate(tail):
            host_t = t0 + i / rate
            raw = int((v / 4.096) * 2048)
            samples.append(
                Sample(
                    timestamp_device_us=int(i * 1_000_000 / rate),
                    raw_adc=raw,
                    voltage=v,
                    lead_off=False,
                    timestamp_host=host_t,
                    session_id=session_id,
                    source=PLAYBACK,
                )
            )
        buffer.clear()
        buffer.extend(samples)
        return len(samples)

    def _run(self) -> None:
        interval = 1.0 / self._rate
        next_t = time.time()
        while not self._stop.is_set():
            if self._paused.is_set():
                time.sleep(0.05)
                next_t = time.time()
                continue
            if self._index >= len(self._voltages):
                self._index = 0
            v = self._voltages[self._index]
            raw = int((v / 4.096) * 2048)
            sample = Sample(
                timestamp_device_us=int(self._index * 1_000_000 / self._rate),
                raw_adc=raw,
                voltage=v,
                lead_off=False,
                session_id=self.session_id,
                source=PLAYBACK,
            )
            self.buffer.append(sample)
            if self.on_sample:
                self.on_sample(sample)
            self._index += 1
            next_t += interval
            sleep = next_t - time.time()
            if sleep > 0:
                time.sleep(sleep)