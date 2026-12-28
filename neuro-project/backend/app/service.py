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
from backend.app.acquisition.signal_source import ADS1015, DEMO, PLAYBACK, TEST_WAVE, UNKNOWN, REPEAT_WINDOW_SAMPLES, find_repeat_period
from backend.app.config import config
from backend.app.experiments.manager import ExperimentManager
from backend.app.experiments.summary import aggregate_trial, save_summary, summarize_trials
from backend.app.firmware_upload import FirmwareUploadError, resolve_upload_port
from backend.app.ml.inference import InferenceEngine
from backend.app.ml.trainer_service import TrainerService
from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.band_settings import get_enabled_bands
from backend.app.signal_processing.game_control import compute_control_snapshot, control_to_dict
from backend.app.signal_processing.waveform_display import build_display_waveform
from backend.app.label_buzzer import CUE_GAP_S, experiment_phase_beeps, should_pulse_label_buzzer
from backend.app.logging_setup import get_logger
from backend.app.storage.recordings import RecordingStore

log = get_logger(__name__)

# A connected converter that sends nothing for this long counts as missing.
SIGNAL_STALL_SECONDS = 3.0


class RecordingRefused(ValueError):
    """The current signal may not be recorded without test mode."""


class NeuroRuntime:
    def __init__(self) -> None:
        self.buffer = SampleBuffer()
        self.recording = RecordingStore()
        self.experiment = ExperimentManager(on_phase=self._on_experiment_phase)
        self.inference = InferenceEngine()
        self.trainer = TrainerService(on_trained=lambda _r: self.inference._load_model())
        self.compare = ComparePlaybackEngine()
        self.source: Optional[BaseSignalSource] = None
        self.playback: Optional[FilePlaybackSource] = None
        self.latest_payload: Dict = {}
        self._cached_waveform: Dict = {}
        self._lock = threading.Lock()
        self._serial_connect_lock = threading.Lock()
        self._analysis_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.demo_mode = False
        self.playback_mode = False
        self.recording_label: str = ""
        self._prev_recording_label: str = ""
        self._stable_lead_status: str = "waiting"
        self._lead_candidate: str = "waiting"
        self._lead_candidate_since: float = 0.0
        self._cue_buzzer_until: float = 0.0
        self._last_game_buzzer_at: float = 0.0
        self._prev_blink_active: bool = False
        self._bands_ema: Dict[str, Dict[str, float]] = {}
        self._last_display_bands: Dict = {}
        self._cue_count: int = 0
        self._experiment_trial_id: str = ""
        self._experiment_owns_recording = False
        # Trial results: analysis windows collected during the current stimulus phase.
        self._trial_lock = threading.Lock()
        self._stimulus_windows: list[Dict] = []
        self._stimulus_trial: Optional[tuple[str, int, str]] = None
        self._trial_results: list[Dict] = []
        self.last_experiment_summary: Optional[Dict] = None
        self.started_at = time.time()
        self._last_analysis_error_log = 0.0
        self._recording_stop_reason: str = ""  # set when a running recording must end
        self._recording_started_at: float = 0.0
        self.recording_alert: str = ""  # shown until the next recording starts
        self._repeat_period: Optional[int] = None

    # ---- signal source and recording rules ------------------------------------

    def signal_source(self) -> str:
        """What the current samples are: one of ``signal_source.SOURCES``."""
        src = self.source
        if self.demo_mode:
            return DEMO
        if self.playback_mode:
            return PLAYBACK
        if src is None or not src.connected:
            return UNKNOWN
        return getattr(getattr(src, "stats", None), "signal_source", UNKNOWN)

    def firmware_mode(self) -> str:
        if self.demo_mode or self.playback_mode or self.source is None:
            return "unknown"
        return getattr(getattr(self.source, "stats", None), "firmware_mode", "unknown")

    def recording_block_reason(self) -> str:
        """Why the current signal is not a real measurement; empty if it is."""
        source = self.signal_source()
        if source == ADS1015:
            stats = getattr(self.source, "stats", None)
            last = max(getattr(stats, "last_sample_at", 0.0), self._recording_started_at)
            if self.recording.active and time.time() - last > SIGNAL_STALL_SECONDS:
                return f"No samples arrived for {SIGNAL_STALL_SECONDS:.0f} seconds"
            return ""
        if source == TEST_WAVE:
            return "The ESP32 is sending its test wave, not a measurement"
        if source == DEMO:
            return "The demo signal is on, not a measurement"
        if source == PLAYBACK:
            return "An old recording is being played back, not a measurement"
        if self.source is None or not self.source.connected:
            return "The ESP32 is not connected"
        if self.firmware_mode() == "no_adc":
            return "The ADS1015 is missing"
        return "The ESP32 has not confirmed that the ADS1015 is working"

    def start_recording(
        self,
        participant_code: str,
        protocol: str = "manual",
        notes: str = "",
        test_mode: bool = False,
    ):
        if not test_mode:
            reason = self.recording_block_reason()
            if reason:
                raise RecordingRefused(f"Recording refused: {reason}. Choose test mode to record it as test data.")
        self._recording_stop_reason = ""
        self.recording_alert = ""
        self._recording_started_at = time.time()
        return self.recording.start(
            participant_code,
            protocol,
            notes,
            test_mode=test_mode,
            signal_source=self.signal_source(),
            firmware_mode=self.firmware_mode(),
        )

    def _recording_is_test(self) -> bool:
        meta = self.recording.metadata
        return bool(meta and meta.test_mode)

    def enforce_recording_source(self) -> None:
        """Stop a normal recording as soon as its signal is no longer a measurement."""
        if not self.recording.active or self._recording_is_test():
            return
        reason = self._recording_stop_reason or self.recording_block_reason()
        if not reason:
            return
        self._recording_stop_reason = reason  # rejects any sample that arrives meanwhile
        self.recording_alert = f"Recording stopped: {reason}."
        log.warning(self.recording_alert)
        if self.experiment.active:
            self.stop_experiment()
        if self.recording.active:
            self.recording.stop(reason)

    def set_test_wave(self, on: bool) -> None:
        """Ask the ESP32 to start or stop its synthetic test wave."""
        src = self._hardware_source()
        if src is None:
            raise ValueError("Connect the ESP32 first")
        if not src.send_command(f"# cmd testwave {'on' if on else 'off'}"):
            raise ValueError("Could not send the command to the ESP32")

    def test_mode_on(self) -> bool:
        return self.demo_mode or self.signal_source() == TEST_WAVE or (
            self.recording.active and self._recording_is_test()
        )

    def connect_serial(self, port: Optional[str] = None) -> None:
        with self._serial_connect_lock:
            try:
                chosen = resolve_upload_port(port or config.serial_port)
            except FirmwareUploadError as exc:
                raise ValueError(str(exc)) from exc
            src = self.source
            if (
                not self.demo_mode
                and not self.playback_mode
                and isinstance(src, SerialADS1015Source)
                and src.connected
                and src.port.upper() == chosen.upper()
            ):
                log.debug("Serial already connected on %s", chosen)
                return
            had_serial = isinstance(src, SerialADS1015Source) and src.connected
            self._disconnect_source()
            if had_serial:
                # Windows needs the COM handle fully released before pyserial can reopen.
                time.sleep(0.4)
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
                    log.debug("cleanup after failed serial start", exc_info=True)
                raise
            log.info("Serial source connected on %s", config.serial_port)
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
        log.info("Demo source started (mode=%s)", mode)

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

    ALLOWED_LABELS = frozenset({"", "BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"})

    def set_recording_label(self, label: str) -> str:
        if label not in self.ALLOWED_LABELS:
            raise ValueError(f"Invalid label: {label}")
        prev = self.recording_label
        if should_pulse_label_buzzer(prev, label):
            self.pulse_buzzer(1)
        self._prev_recording_label = prev
        self.recording_label = label
        return label

    def _hardware_source(self) -> Optional[SerialADS1015Source]:
        src = self.source
        if (
            isinstance(src, SerialADS1015Source)
            and src.connected
            and not self.demo_mode
            and not self.playback_mode
        ):
            return src
        return None

    def pulse_buzzer_game(self, beeps: int = 1, min_interval_s: float = 0.05) -> bool:
        """Rate-limited buzz for dino obstacle cues (separate from trial cues)."""
        now = time.time()
        if beeps <= 1 and now - self._last_game_buzzer_at < min_interval_s:
            return False
        self._last_game_buzzer_at = now
        self.pulse_buzzer(beeps)
        return True

    def pulse_buzzer(self, beeps: int = 1) -> None:
        """Sound ``beeps`` short cues on the ESP32 buzzer (GPIO26).

        The UI mirrors the cue in demo/playback too, so trials can be rehearsed
        without hardware.
        """
        if beeps <= 0:
            return
        self._cue_count += 1
        self._cue_buzzer_until = time.time() + beeps * CUE_GAP_S
        src = self._hardware_source()
        if src is None:
            return
        src.send_command("# cmd buzz")
        for i in range(1, beeps):
            t = threading.Timer(i * CUE_GAP_S, src.send_command, args=("# cmd buzz",))
            t.daemon = True
            t.start()

    def hold_buzzer_test(self, seconds: float = 3.0) -> None:
        """Continuous GPIO26 HIGH for wiring checks (meter should read ~3.3 V)."""
        self._cue_count += 1
        self._cue_buzzer_until = time.time() + max(0.5, seconds)
        src = self._hardware_source()
        if src is None:
            return
        src.send_command("# cmd buzzhold")

    # ---- guided experiments -------------------------------------------------

    def start_experiment(self, protocol: str, participant_alias: str, test_mode: bool = False) -> Dict:
        self.stop_experiment()
        if not self.recording.active:
            # Trials are only useful for training if the samples are saved with labels.
            self.start_recording(participant_alias, protocol, "auto-started by experiment", test_mode)
            self._experiment_owns_recording = True
        self.experiment.start(protocol, self.recording.session_id)
        return self.experiment.get_state()

    def stop_experiment(self) -> Dict:
        self.experiment.stop()
        return self.experiment.get_state()

    def _on_experiment_phase(self, phase: str, condition: str, trial_id: str) -> None:
        if phase == "baseline":
            label = "REST"
        elif phase == "stimulus":
            label = condition
        else:
            # recovery is a transition (eyes re-opening etc.) -> leave unlabeled
            label = ""
        self._experiment_trial_id = trial_id if phase in ("baseline", "stimulus", "recovery") else ""
        self._track_trial_phase(phase, condition, trial_id)
        self._prev_recording_label = self.recording_label
        self.recording_label = label
        self.pulse_buzzer(experiment_phase_beeps(phase))
        if phase in ("done", "stopped"):
            self._finish_experiment_summary(phase)
        if phase in ("done", "stopped") and self._experiment_owns_recording:
            self._experiment_owns_recording = False
            self.recording.stop(self._recording_stop_reason)
        if phase in ("done", "stopped"):
            self.maybe_auto_retrain()

    def maybe_auto_retrain(self) -> None:
        """Retrain on all labeled recordings once new labeled data is saved."""
        from backend.app.storage.settings_store import settings_store

        if not settings_store.get().get("auto_retrain", True):
            return
        if self.recording.active:
            return  # the file is still being written; retrain when it is closed
        self.trainer.request_auto_retrain()

    # ---- trial results ------------------------------------------------------

    def _track_trial_phase(self, phase: str, condition: str, trial_id: str) -> None:
        with self._trial_lock:
            # Close the previous stimulus window whenever the phase moves on.
            if self._stimulus_trial is not None and phase != "stimulus":
                tid, number, cond = self._stimulus_trial
                self._trial_results.append(
                    aggregate_trial(tid, number, cond, self._stimulus_windows)
                )
                self._stimulus_trial = None
                self._stimulus_windows = []
            if phase == "stimulus":
                current = self.experiment.current
                number = current.trial_number if current else len(self._trial_results) + 1
                self._stimulus_trial = (trial_id, number, condition)
                self._stimulus_windows = []

    def _collect_stimulus_window(self, payload: Dict) -> None:
        if self._stimulus_trial is None or not payload:
            return
        with self._trial_lock:
            if self._stimulus_trial is not None:
                self._stimulus_windows.append(
                    {
                        "bands": payload.get("bands"),
                        "prediction": payload.get("prediction"),
                        "artifact": payload.get("artifact"),
                        "signalQuality": payload.get("signalQuality"),
                    }
                )

    def _finish_experiment_summary(self, status: str) -> None:
        with self._trial_lock:
            trials = list(self._trial_results)
            self._trial_results = []
            self._stimulus_trial = None
            self._stimulus_windows = []
        sid = self.experiment.session_id
        if not sid:
            return
        protocol = self.experiment.protocol.name if self.experiment.protocol else None
        doc = save_summary(sid, protocol, status, trials)
        self.last_experiment_summary = doc
        if self.recording.active and self.recording.metadata is not None:
            self.recording.metadata.extra["experiment_summary"] = doc["summary"]
        log.info("Experiment %s %s: %d trials summarised", sid, status, len(trials))

    def get_experiment_summary(self) -> Dict:
        """Live summary while running, else the last finished experiment."""
        if self.experiment.active:
            with self._trial_lock:
                trials = list(self._trial_results)
            return {
                "session_id": self.experiment.session_id,
                "protocol": self.experiment.protocol.name if self.experiment.protocol else None,
                "status": "running",
                "summary": summarize_trials(trials),
                "trials": trials,
            }
        return self.last_experiment_summary or {"status": "none", "summary": summarize_trials([]), "trials": []}

    def _disconnect_source(self) -> None:
        self._stop.set()
        if self._analysis_thread and self._analysis_thread.is_alive():
            self._analysis_thread.join(timeout=3.0)
        self._analysis_thread = None
        if self.recording.active and not self._recording_is_test():
            self._recording_stop_reason = "The signal source was disconnected"
            self.enforce_recording_source()
        if self.source:
            try:
                self.source.stop()
            except Exception:
                log.warning("Error while stopping signal source", exc_info=True)
        self.source = None
        self.playback = None
        self.playback_mode = False
        self.buffer.clear()
        with self._lock:
            self._cached_waveform = {}
            self.latest_payload = {}
        self._bands_ema = {}
        self._last_display_bands = {}
        self._stop.clear()
        self._repeat_period = None
        self._stable_lead_status = "waiting"
        self._lead_candidate = "waiting"
        self._lead_candidate_since = 0.0

    def disconnect(self) -> None:
        self.stop_experiment()
        self._disconnect_source()
        self.stop_compare_playback()

    def shutdown(self) -> None:
        """Stop every worker thread and flush an open recording (app shutdown)."""
        log.info("Runtime shutting down")
        for step, fn in (
            ("experiment", self.stop_experiment),
            ("source", self._disconnect_source),
            ("compare", self.stop_compare_playback),
        ):
            try:
                fn()
            except Exception:
                log.exception("Shutdown step %s failed", step)
        if self.recording.active:
            try:
                meta = self.recording.stop()
                log.info("Flushed open recording %s on shutdown", meta.session_id if meta else "?")
            except Exception:
                log.exception("Could not flush recording on shutdown")

    def health(self) -> Dict:
        analysis_alive = bool(self._analysis_thread and self._analysis_thread.is_alive())
        src = self.source
        return {
            "uptime_s": round(time.time() - self.started_at, 1),
            "source": type(src).__name__ if src else None,
            "source_connected": bool(src and src.connected),
            "analysis_thread_alive": analysis_alive,
            "recording": self.recording.active,
            "experiment_active": self.experiment.active,
            "model_loaded": self.inference.model is not None,
        }

    def _analysis_window_seconds(self) -> float:
        return max(config.window_seconds, config.band_analysis_seconds)

    def _smooth_bands(self, bands: Dict) -> Dict:
        if not bands:
            return bands
        alpha = config.band_ui_ema_alpha
        out: Dict = {}
        for key, values in bands.items():
            if not isinstance(values, dict):
                continue
            prev = self._bands_ema.get(key, {})
            row: Dict[str, float] = {}
            for metric in ("absolute", "relative"):
                if metric not in values:
                    continue
                val = float(values[metric])
                old = prev.get(metric)
                row[metric] = val if old is None else alpha * val + (1.0 - alpha) * old
            out[key] = row
            self._bands_ema[key] = row
        return out

    def _finalize_analysis_payload(self, payload: Dict) -> Dict:
        payload = dict(payload)
        payload.pop("waveform", None)
        reliable = bool(payload.get("bands_reliable") and payload.get("bands"))
        if reliable:
            payload["bands"] = self._smooth_bands(payload["bands"])
            self._last_display_bands = payload["bands"]
            status = "live"
        elif self._last_display_bands:
            payload["bands"] = dict(self._last_display_bands)
            status = "held"
        else:
            status = "warming_up"
        payload["bands_status"] = status
        art = str((payload.get("artifact") or {}).get("type") or "")
        if status == "held" and art in ("lead_off", "clipping", "movement"):
            payload["bands_note"] = art
        elif status == "warming_up":
            payload["bands_note"] = "warming_up"
        else:
            payload.pop("bands_note", None)
        payload.pop("bands_reliable", None)
        return payload

    def _prime_analysis_from_buffer(self) -> None:
        seconds = self._analysis_window_seconds()
        x = self.buffer.get_voltage_array(seconds)
        if x.size == 0:
            return
        lead_off = False
        eff = self.buffer.effective_rate_hz() or config.sampling_rate
        if self.playback_mode and self.playback:
            eff = float(self.playback._rate)
        artifact = detect_artifacts(x, lead_off=lead_off, fs=eff)
        ts = int(time.time() * 1_000_000)
        payload = self._finalize_analysis_payload(
            self.inference.predict_window(x, ts, artifact, lead_off, eff)
        )
        win = float(config.ui_waveform_seconds)
        span = self.buffer.span_seconds(win)
        wf_voltages = self.buffer.get_voltage_array(win)
        self._cached_waveform = build_display_waveform(
            wf_voltages,
            seconds=win,
            max_points=config.ui_waveform_max_points,
            fs=eff,
            span_seconds=span or win,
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
                self.enforce_recording_source()
                seconds = self._analysis_window_seconds()
                x = self.buffer.get_voltage_array(seconds)
                self._repeat_period = find_repeat_period(x[-REPEAT_WINDOW_SAMPLES:])
                if x.size == 0:
                    # Converter lost or signal switched: do not keep showing the old one.
                    self._bands_ema = {}
                    self._last_display_bands = {}
                    with self._lock:
                        self.latest_payload = {}
                        self._cached_waveform = {}
                lead_off = self._effective_lead_off()
                eff = self.buffer.effective_rate_hz() or config.sampling_rate
                if self.playback_mode and self.playback:
                    eff = float(self.playback._rate) or config.sampling_rate
                artifact = detect_artifacts(x, lead_off=lead_off, fs=eff)
                ts = int(time.time() * 1_000_000)
                if x.size > 0:
                    payload = self._finalize_analysis_payload(
                        self.inference.predict_window(x, ts, artifact, lead_off, eff)
                    )
                    self._collect_stimulus_window(payload)
                    with self._lock:
                        self.latest_payload = payload
            except Exception:
                now = time.time()
                if now - self._last_analysis_error_log > 10.0:
                    self._last_analysis_error_log = now
                    log.warning("analysis loop iteration failed", exc_info=True)
            self._stop.wait(interval)

    def _effective_lead_off(self) -> bool:
        stats = getattr(self.source, "stats", None)
        if self.buffer.has_samples():
            recent = self.buffer.get_recent(0.04)
            if len(recent) >= 2:
                on = sum(1 for s in recent if s.lead_off)
                return on > len(recent) // 2
            return self.buffer.last_lead_off()
        if stats and stats.status_seen and stats.lead_off_reported is not None:
            return bool(stats.lead_off_reported)
        return False

    def _raw_lead_status(self) -> str:
        stats = getattr(self.source, "stats", None)
        if (
            self.source
            and not self.demo_mode
            and not self.playback_mode
            and isinstance(stats, object)
            and getattr(stats, "connected", False)
        ):
            if self.buffer.size() < 50 and not getattr(stats, "status_seen", False):
                return "waiting"
            if self._effective_lead_off():
                return "disconnected"
            return "connected"
        if self.buffer.has_samples():
            return "disconnected" if self._effective_lead_off() else "connected"
        return "waiting"

    def _lead_status_string(self) -> str:
        now = time.time()
        raw = self._raw_lead_status()
        if raw != self._lead_candidate:
            self._lead_candidate = raw
            self._lead_candidate_since = now
        elif now - self._lead_candidate_since >= 0.02:
            self._stable_lead_status = raw
        return self._stable_lead_status

    def _buzzer_state(self, hw: bool, lead: str) -> tuple[bool, Optional[str]]:
        now = time.time()
        if now < self._cue_buzzer_until:
            return True, "label_cue"
        if hw and lead == "disconnected":
            return True, "lead"
        return False, None

    def _ads_status_label(self) -> tuple[bool, bool, str]:
        """Returns (ads_detected, fallback_mode, ads_ui_state: ok|checking|missing)."""
        src = self.source
        stats = getattr(src, "stats", None)
        if self.demo_mode or self.playback_mode:
            return True, False, "ok"
        if not src or not getattr(src, "connected", False):
            return False, False, "checking"
        # Only the firmware's own report counts; arriving samples may be the test wave.
        fb = bool(getattr(stats, "fallback_mode", False))
        if getattr(stats, "ads_detected", False):
            return True, fb, "ok"
        if self.firmware_mode() == "unknown":
            return False, fb, "checking"
        return False, fb, "missing"

    def get_status(self) -> Dict:
        src = self.source
        connected = bool(src and src.connected)
        eff = self.buffer.effective_rate_hz()
        stats = getattr(src, "stats", None)
        ads_ok, fallback, ads_state = self._ads_status_label()
        lead = self._lead_status_string()
        hw = connected and not self.demo_mode and not self.playback_mode
        buzzer_active, buzzer_reason = self._buzzer_state(hw, lead)
        i2c_diag = getattr(stats, "i2c_diag", "") if stats else ""
        return {
            "esp32_connected": hw,
            "ads1015_detected": ads_ok,
            "ads_checking": ads_state == "checking",
            "fallback_mode": fallback,
            "i2c_diag": i2c_diag,
            "ads_recovery_hint":
                "ADS1015: VDD 3.3V, GND, SDA GPIO21, SCL GPIO22, ADDR→GND (0x48). "
                "Signal path to A0: TO CONFIRM (see docs/ADS1015_WIRING.md).",
            "sample_rate_hz": round(eff, 1),
            "signal_source": self.signal_source(),
            "firmware_mode": self.firmware_mode(),
            "test_mode": self.test_mode_on(),
            "repeat_period_samples": self._repeat_period,
            "lead_status": lead,
            "buzzer_active": buzzer_active,
            "buzzer_reason": buzzer_reason,
            "buzzer_cue_count": self._cue_count,
            "led_active": lead == "connected" and hw and ads_ok,
            "demo_mode": self.demo_mode,
            "simulation_mode": self.demo_mode or self.playback_mode,
            "playback_mode": self.playback_mode,
            "playback_session": getattr(self.playback, "session_id", None),
            "playback_participant": getattr(self.playback, "_participant", None) if self.playback else None,
            "playback_source": getattr(self.playback, "recorded_source", None),
            "recording": self.recording.active,
            "recording_test_mode": self.recording.active and self._recording_is_test(),
            "recording_block_reason": self.recording_block_reason(),
            "recording_alert": self.recording_alert,
            "recording_period": self.recording.period,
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

    def _refresh_display_waveform(self) -> None:
        """Rebuild the UI trace from the live ring buffer (called at ui_update_hz)."""
        if not self.buffer.has_samples():
            return
        eff = self.buffer.effective_rate_hz() or config.sampling_rate
        if self.playback_mode and self.playback:
            eff = float(self.playback._rate) or config.sampling_rate
        win = float(config.ui_waveform_seconds)
        span = self.buffer.span_seconds(win)
        wf_voltages = self.buffer.get_voltage_array(win)
        wf = build_display_waveform(
            wf_voltages,
            seconds=win,
            max_points=config.ui_waveform_max_points,
            fs=eff,
            span_seconds=span or win,
        )
        with self._lock:
            self._cached_waveform = wf

    def _refresh_game_control(self, payload: Dict) -> None:
        if not self.buffer.has_samples():
            payload["control"] = {
                "blink_edge": False,
                "blink_active": False,
                "eyes_closed": False,
                "prediction": payload.get("prediction") or "",
            }
            return
        eff = self.buffer.effective_rate_hz() or config.sampling_rate
        if self.playback_mode and self.playback:
            eff = float(self.playback._rate) or config.sampling_rate
        short = self.buffer.get_voltage_array(2.05)
        lead = self._effective_lead_off()
        pred = str(payload.get("prediction") or "")
        state, self._prev_blink_active = compute_control_snapshot(
            short, eff, lead, pred if pred not in ("", "NO_MODEL", "UNCERTAIN") else None, self._prev_blink_active
        )
        payload["control"] = control_to_dict(state)

    def get_live_payload(self) -> Dict:
        self._refresh_display_waveform()
        payload = self._public_live_snapshot()
        self._refresh_game_control(payload)
        cmp = self.compare.get_payload()
        if cmp:
            payload["compare"] = cmp
            payload["playback"] = cmp
        return payload

    def on_sample_for_recording(self, sample) -> None:
        if not self.recording.active:
            return
        if not self._recording_is_test():
            if not self._recording_stop_reason and sample.source != ADS1015:
                self._recording_stop_reason = self.recording_block_reason() or "The signal source changed"
            if self._recording_stop_reason:
                return  # the analysis loop closes the recording
        if self.recording_label or self._experiment_trial_id:
            sample = replace(
                sample,
                stimulus_label=self.recording_label or sample.stimulus_label,
                trial_id=self._experiment_trial_id or sample.trial_id,
            )
        self.recording.write_sample(sample)


runtime = NeuroRuntime()