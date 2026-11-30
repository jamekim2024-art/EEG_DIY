"""Central runtime orchestrating acquisition, processing, and inference."""

from __future__ import annotations

import threading
import time
from dataclasses import replace
from typing import Dict, Optional

import numpy as np

from backend.app.acquisition.base_source import BaseSignalSource
from backend.app.acquisition.compare_playback import ComparePlaybackEngine
from backend.app.acquisition.demo_source import DemoSyntheticSource
from backend.app.acquisition.playback_source import FilePlaybackSource
from backend.app.acquisition.sample_buffer import SampleBuffer
from backend.app.acquisition.serial_reader import SerialADS1015Source
from backend.app.config import config
from backend.app.experiments.manager import ExperimentManager
from backend.app.firmware_upload import FirmwareUploadError, resolve_upload_port
from backend.app.ml.inference import InferenceEngine
from backend.app.ml.train import train_and_select
from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.band_settings import ALL_BAND_KEYS, get_enabled_bands
from backend.app.storage.recordings import RecordingStore


class NeuroRuntime:
    def __init__(self) -> None:
        self.buffer = SampleBuffer()
        self.recording = RecordingStore()
        self.experiment = ExperimentManager()
        self.inference = InferenceEngine()
        self.compare = ComparePlaybackEngine()
        self.source: Optional[BaseSignalSource] = None
        self.playback: Optional[FilePlaybackSource] = None
        self.latest_payload: Dict = {}
        self._lock = threading.Lock()
        self._analysis_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.demo_mode = False
        self.playback_mode = False
        self.recording_label: str = ""

    def connect_serial(self, port: Optional[str] = None) -> None:
        try:
            chosen = resolve_upload_port(port or config.serial_port)
        except FirmwareUploadError as exc:
            raise ValueError(str(exc)) from exc
        self.disconnect()
        self.demo_mode = False
        self.playback_mode = False
        config.serial_port = chosen
        source = SerialADS1015Source(
            port=config.serial_port,
            buffer=self.buffer,
            on_sample=self.on_sample_for_recording,
        )
        try:
            source.start()
        except Exception:
            try:
                source.stop()
            except Exception:
                pass
            raise
        self.source = source
        self._start_analysis()

    def connect_demo(self, mode: str = "alpha") -> None:
        self.disconnect()
        self.demo_mode = True
        self.playback_mode = False
        self.source = DemoSyntheticSource(
            mode=mode,
            buffer=self.buffer,
            on_sample=self.on_sample_for_recording,
        )
        self.source.start()
        self._start_analysis()

    def connect_playback(self, session_id: str) -> None:
        self.disconnect()
        self.demo_mode = False
        self.playback_mode = True
        self.playback = FilePlaybackSource(
            session_id=session_id,
            buffer=self.buffer,
            on_sample=self.on_sample_for_recording,
        )
        self.playback.load()
        self.source = self.playback
        self.source.start()
        self._start_analysis()

    def start_compare_playback(self, session_id: str) -> None:
        self.compare.start(session_id)

    def stop_compare_playback(self) -> None:
        self.compare.stop()

    def set_recording_label(self, label: str) -> str:
        allowed = {"", "BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"}
        if label not in allowed:
            raise ValueError(f"Invalid label: {label}")
        self.recording_label = label
        return label

    def disconnect(self) -> None:
        self._stop.set()
        if self._analysis_thread and self._analysis_thread.is_alive():
            self._analysis_thread.join(timeout=3.0)
        self._analysis_thread = None
        if self.source:
            try:
                self.source.stop()
            except Exception:
                pass
        self.source = None
        self.playback = None
        self.playback_mode = False
        self._stop.clear()

    def _start_analysis(self) -> None:
        if self._analysis_thread and self._analysis_thread.is_alive():
            self._stop.set()
            self._analysis_thread.join(timeout=3.0)
        self._analysis_thread = None
        self._stop.clear()
        self._analysis_thread = threading.Thread(target=self._analysis_loop, daemon=True)
        self._analysis_thread.start()

    def _analysis_loop(self) -> None:
        interval = 1.0 / config.analysis_update_hz
        while not self._stop.is_set():
            try:
                seconds = max(config.window_seconds, 5.0)
                x = self.buffer.get_voltage_array(seconds)
                lead_off = self.buffer.last_lead_off()
                eff = self.buffer.effective_rate_hz()
                artifact = detect_artifacts(x, lead_off=lead_off)
                ts = int(time.time() * 1_000_000)
                payload = self.inference.predict_window(x, ts, artifact, lead_off, eff)
                payload["status"] = self.get_status()
                with self._lock:
                    self.latest_payload = payload
            except Exception:
                pass
            time.sleep(interval)

    def get_status(self) -> Dict:
        src = self.source
        connected = bool(src and src.connected)
        ads = bool(src and src.ads_detected) if src else False
        eff = self.buffer.effective_rate_hz()
        stats = getattr(src, "stats", None)
        return {
            "esp32_connected": connected and not self.demo_mode and not self.playback_mode,
            "ads1015_detected": ads and not getattr(stats, "fallback_mode", False),
            "fallback_mode": bool(getattr(stats, "fallback_mode", False))
            and connected
            and not self.demo_mode
            and not self.playback_mode,
            "sample_rate_hz": round(eff, 1),
            "lead_status": "disconnected" if self.buffer.last_lead_off() else "connected",
            "buzzer_active": self.buffer.last_lead_off()
            and connected
            and not self.demo_mode,
            "led_active": (not self.buffer.last_lead_off())
            and connected
            and not self.demo_mode,
            "demo_mode": self.demo_mode,
            "simulation_mode": self.demo_mode or self.playback_mode,
            "playback_mode": self.playback_mode,
            "playback_session": getattr(self.playback, "session_id", None),
            "recording": self.recording.active,
            "recording_label": self.recording_label,
            "experiment": self.experiment.get_state(),
            "received_samples": getattr(stats, "received", 0) if stats else self.buffer.size(),
            "malformed_packets": getattr(stats, "malformed", 0) if stats else 0,
            "effective_hz": eff,
            "enabled_bands": sorted(get_enabled_bands()),
            "compare_playback_active": self.compare.active,
        }

    def get_fresh_waveform(self, seconds: float = 8.0) -> dict:
        """Return latest raw/filtered voltage for high-rate UI streaming."""
        from backend.app.signal_processing.filters import preprocess_signal

        raw = self.buffer.get_voltage_array(seconds)
        if raw.size == 0:
            return {"raw": [], "filtered": [], "time_s": [], "sample_rate": config.sampling_rate}
        filtered = preprocess_signal(raw, realtime=True)
        n = raw.size
        fs = config.sampling_rate
        time_s = [i / fs for i in range(n)]
        return {
            "raw": raw.tolist(),
            "filtered": filtered.tolist(),
            "time_s": time_s,
            "sample_rate": fs,
        }

    def get_live_payload(self) -> Dict:
        with self._lock:
            payload = dict(self.latest_payload)
        payload["waveform"] = self.get_fresh_waveform(8.0)
        payload["enabled_bands"] = sorted(get_enabled_bands())
        cmp = self.compare.get_payload()
        if cmp:
            payload["playback"] = cmp
        return payload

    def on_sample_for_recording(self, sample) -> None:
        if not self.recording.active:
            return
        if self.recording_label:
            sample = replace(sample, stimulus_label=self.recording_label)
        self.recording.write_sample(sample)


runtime = NeuroRuntime()