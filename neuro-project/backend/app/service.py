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
from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.band_settings import get_enabled_bands
from backend.app.signal_processing.waveform_display import build_display_waveform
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
        self._cached_waveform: Dict = {}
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
        self._disconnect_source()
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
        self._disconnect_source()
        self.demo_mode = True
        self.playback_mode = False
        self.source = DemoSyntheticSource(
            mode=mode,
            buffer=self.buffer,
            on_sample=self.on_sample_for_recording,
        )
        self.source.start()
        self._start_analysis()

    def connect_playback(self, session_id: str) -> Dict:
        self._disconnect_source()
        self.demo_mode = False
        self.playback_mode = True
        self.playback = FilePlaybackSource(
            session_id=session_id,
            buffer=self.buffer,
            on_sample=self.on_sample_for_recording,
        )
        self.playback.load()
        seeded = FilePlaybackSource.seed_buffer(
            self.buffer,
            self.playback._voltages,
            self.playback._rate,
            session_id,
            seconds=config.ui_waveform_seconds,
        )
        self.playback._index = seeded
        self._prime_analysis_from_buffer()
        self.source = self.playback
        self.source.start()
        self._start_analysis()
        snap = self._public_live_snapshot()
        snap.update(
            {
                "session_id": session_id,
                "participant": self.playback.participant_alias(),
                "seeded_samples": len(self.playback._voltages),
                "playback_mode": True,
            }
        )
        return snap

    def start_compare_playback(self, session_id: str) -> Dict:
        return self.compare.start(session_id)

    def stop_compare_playback(self) -> None:
        self.compare.stop()

    def set_recording_label(self, label: str) -> str:
        allowed = {"", "BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"}
        if label not in allowed:
            raise ValueError(f"Invalid label: {label}")
        self.recording_label = label
        return label

    def _disconnect_source(self) -> None:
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
        self.buffer.clear()
        with self._lock:
            self._cached_waveform = {}
            self.latest_payload = {}
        self._stop.clear()

    def disconnect(self) -> None:
        self._disconnect_source()
        self.stop_compare_playback()

    def _prime_analysis_from_buffer(self) -> None:
        seconds = max(config.window_seconds, 5.0)
        x = self.buffer.get_voltage_array(seconds)
        if x.size == 0:
            return
        lead_off = False
        eff = self.buffer.effective_rate_hz() or config.sampling_rate
        if self.playback_mode and self.playback:
            eff = float(self.playback._rate)
        artifact = detect_artifacts(x, lead_off=lead_off)
        ts = int(time.time() * 1_000_000)
        payload = self.inference.predict_window(x, ts, artifact, lead_off, eff)
        payload.pop("waveform", None)
        self._cached_waveform = build_display_waveform(
            x,
            seconds=config.ui_waveform_seconds,
            max_points=config.ui_waveform_max_points,
        )
        with self._lock:
            self.latest_payload = payload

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
                lead_off = self._effective_lead_off()
                eff = self.buffer.effective_rate_hz()
                if self.playback_mode and eff <= 0:
                    eff = config.sampling_rate
                artifact = detect_artifacts(x, lead_off=lead_off)
                ts = int(time.time() * 1_000_000)
                payload = self.inference.predict_window(x, ts, artifact, lead_off, eff)
                payload.pop("waveform", None)
                if x.size > 0:
                    wf = build_display_waveform(
                        x,
                        seconds=config.ui_waveform_seconds,
                        max_points=config.ui_waveform_max_points,
                    )
                    with self._lock:
                        self._cached_waveform = wf
                        self.latest_payload = payload
                elif payload:
                    with self._lock:
                        self.latest_payload = payload
            except Exception:
                pass
            time.sleep(interval)

    def _effective_lead_off(self) -> bool:
        stats = getattr(self.source, "stats", None)
        if stats and stats.status_seen and stats.lead_off_reported is not None:
            return bool(stats.lead_off_reported)
        if not self.buffer.has_samples():
            return False
        return self.buffer.last_lead_off()

    def _lead_status_string(self) -> str:
        stats = getattr(self.source, "stats", None)
        if (
            self.source
            and not self.demo_mode
            and not self.playback_mode
            and isinstance(stats, object)
            and getattr(stats, "connected", False)
        ):
            if not self.buffer.has_samples() and not getattr(stats, "status_seen", False):
                return "waiting"
            if self._effective_lead_off():
                return "disconnected"
            return "connected"
        if self.buffer.has_samples() and self._effective_lead_off():
            return "disconnected"
        if self.buffer.has_samples():
            return "connected"
        return "waiting"

    def _ads_status_label(self) -> tuple[bool, bool, str]:
        """Returns (ads_detected, fallback_mode, ads_ui_state: ok|fallback|checking|missing)."""
        src = self.source
        stats = getattr(src, "stats", None)
        if self.demo_mode or self.playback_mode:
            return True, False, "ok"
        if not src or not getattr(src, "connected", False):
            return False, False, "checking"
        fallback = bool(getattr(stats, "fallback_mode", False))
        ads = bool(getattr(stats, "ads_detected", False))
        received = getattr(stats, "received", 0) if stats else 0
        status_seen = bool(getattr(stats, "status_seen", False)) if stats else False
        if fallback:
            return False, True, "fallback"
        if ads or status_seen or received > 20:
            return True, False, "ok"
        return False, False, "checking"

    def get_status(self) -> Dict:
        src = self.source
        connected = bool(src and src.connected)
        eff = self.buffer.effective_rate_hz()
        stats = getattr(src, "stats", None)
        ads_ok, fallback, ads_state = self._ads_status_label()
        lead = self._lead_status_string()
        hw = connected and not self.demo_mode and not self.playback_mode
        return {
            "esp32_connected": hw,
            "ads1015_detected": ads_ok and not fallback,
            "ads_checking": ads_state == "checking",
            "fallback_mode": fallback and hw,
            "sample_rate_hz": round(eff or config.sampling_rate, 1),
            "lead_status": lead,
            "buzzer_active": lead == "disconnected" and hw,
            "led_active": lead == "connected" and hw,
            "demo_mode": self.demo_mode,
            "simulation_mode": self.demo_mode or self.playback_mode,
            "playback_mode": self.playback_mode,
            "playback_session": getattr(self.playback, "session_id", None),
            "playback_participant": getattr(self.playback, "_participant", None) if self.playback else None,
            "recording": self.recording.active,
            "recording_label": self.recording_label,
            "experiment": self.experiment.get_state(),
            "received_samples": getattr(stats, "received", 0) if stats else self.buffer.size(),
            "malformed_packets": getattr(stats, "malformed", 0) if stats else 0,
            "effective_hz": eff,
            "enabled_bands": sorted(get_enabled_bands()),
            "compare_playback_active": self.compare.active,
        }

    def _public_live_snapshot(self) -> Dict:
        with self._lock:
            payload = dict(self.latest_payload)
            payload["waveform"] = dict(self._cached_waveform)
        payload["enabled_bands"] = sorted(get_enabled_bands())
        return payload

    def get_live_payload(self) -> Dict:
        payload = self._public_live_snapshot()
        cmp = self.compare.get_payload()
        if cmp:
            payload["compare"] = cmp
            payload["playback"] = cmp
        return payload

    def on_sample_for_recording(self, sample) -> None:
        if not self.recording.active:
            return
        if self.recording_label:
            sample = replace(sample, stimulus_label=self.recording_label)
        self.recording.write_sample(sample)


runtime = NeuroRuntime()