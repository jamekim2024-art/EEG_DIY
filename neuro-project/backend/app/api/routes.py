"""REST API routes.

Every request body is a Pydantic model with explicit bounds, so malformed input
is rejected with HTTP 422 before it reaches the runtime.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, field_validator

from backend.app import __version__
from backend.app.acquisition.demo_source import DemoSyntheticSource
from backend.app.api.errors import to_http_error
from backend.app.config import DATA_DIR, MODELS_DIR, RAW_DIR, config
from backend.app.experiments.protocols import MAX_EXPERIMENT_TRIALS, PROTOCOLS, STIMULUS_TYPES
from backend.app.experiments.summary import load_summary
from backend.app.firmware_upload import upload_esp32_firmware
from backend.app.logging_setup import get_logger
from backend.app.ml.train import train_and_select
from backend.app.participants import clean_participant_code
from backend.app.service import runtime
from backend.app.signal_processing.band_settings import ALL_BAND_KEYS, get_enabled_bands, set_enabled_bands
from backend.app.storage.recordings import check_csv_repetition
from backend.app.storage.session_paths import session_csv_path, session_exists, session_meta_path
from backend.app.storage.settings_store import settings_store

log = get_logger(__name__)

router = APIRouter(prefix="/api")

SESSION_ID_RE = r"^[A-Za-z0-9_-]{1,64}$"
# COM12, /dev/ttyUSB0, /dev/cu.usbserial-0001 ...
PORT_RE = r"^[A-Za-z0-9_./\\:-]{1,64}$"
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

SessionId = Annotated[str, Path(pattern=SESSION_ID_RE, description="Recording session id")]
BandName = Literal["delta", "theta", "alpha", "beta", "gamma"]
RecordingLabel = Literal["", "BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"]
TrainLabel = Literal["BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"]
DemoMode = Literal[DemoSyntheticSource.MODES]  # type: ignore[valid-type]


def _clean_text(value: str, *, default: str = "") -> str:
    value = _CONTROL_CHARS.sub(" ", value or "").strip()
    return value or default


class _Strict(BaseModel):
    model_config = {"extra": "forbid", "str_max_length": 2000}


class ConnectRequest(_Strict):
    port: Optional[str] = Field(default=None, pattern=PORT_RE)


class FirmwareUploadRequest(_Strict):
    port: Optional[str] = Field(default=None, pattern=PORT_RE)


class DemoRequest(_Strict):
    mode: DemoMode = "alpha"


class ParticipantMixin(_Strict):
    participant_alias: str = Field(max_length=64)  # a code such as P01, never a name
    test_mode: bool = False

    @field_validator("participant_alias")
    @classmethod
    def _alias(cls, v: str) -> str:
        return clean_participant_code(v)


class RecordingStartRequest(ParticipantMixin):
    protocol: str = Field(default="manual", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    notes: str = Field(default="", max_length=500)

    @field_validator("notes")
    @classmethod
    def _notes(cls, v: str) -> str:
        return _clean_text(v)


class ExperimentStartRequest(ParticipantMixin):
    protocol: str = "eyes_open_vs_closed"

    @field_validator("protocol")
    @classmethod
    def _protocol(cls, v: str) -> str:
        if v not in PROTOCOLS:
            raise ValueError(f"Unknown protocol (choose {', '.join(PROTOCOLS)})")
        return v


class EventRequest(_Strict):
    stimulus_type: Literal[STIMULUS_TYPES]  # type: ignore[valid-type]
    trial_id: str = Field(default="manual", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    phase: Literal["baseline", "stimulus", "recovery", "manual"] = "stimulus"
    instruction: str = Field(default="", max_length=200)


class BandsRequest(_Strict):
    enabled: list[BandName] = Field(min_length=1, max_length=len(ALL_BAND_KEYS))


class RecordingLabelRequest(_Strict):
    label: RecordingLabel


class RecordingPeriodRequest(_Strict):
    period: Literal["", "baseline", "after_condition", "after_nap"]


class TestWaveRequest(_Strict):
    on: bool


class PlaybackRequest(_Strict):
    session_id: str = Field(pattern=SESSION_ID_RE)


class TrainRequest(_Strict):
    session_ids: list[Annotated[str, Field(pattern=SESSION_ID_RE)]] = Field(default_factory=list, max_length=500)
    labels: dict[Annotated[str, Field(pattern=SESSION_ID_RE)], TrainLabel] = Field(default_factory=dict)
    allow_synthetic: bool = False


class SessionUpdateRequest(_Strict):
    participant_alias: Optional[str] = Field(default=None, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator("participant_alias")
    @classmethod
    def _alias(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else clean_participant_code(v)

    @field_validator("notes")
    @classmethod
    def _notes(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_text(v)


class SessionExportRequest(_Strict):
    session_ids: list[Annotated[str, Field(pattern=SESSION_ID_RE)]] = Field(min_length=1, max_length=500)


class SettingsUpdateRequest(_Strict):
    participant_alias: Optional[str] = Field(default=None, max_length=64)
    serial_port: Optional[str] = Field(default=None, pattern=PORT_RE)
    demo_mode: Optional[DemoMode] = None
    default_protocol: Optional[str] = None
    auto_retrain: Optional[bool] = None
    enabled_bands: Optional[list[BandName]] = Field(default=None, min_length=1, max_length=len(ALL_BAND_KEYS))

    @field_validator("participant_alias")
    @classmethod
    def _alias(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else clean_participant_code(v)

    @field_validator("default_protocol")
    @classmethod
    def _protocol(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in PROTOCOLS:
            raise ValueError(f"Unknown protocol (choose {', '.join(PROTOCOLS)})")
        return v


# ---- health / meta -----------------------------------------------------------


@router.get("/health")
def health():
    """Liveness + readiness in one call; 200 while the process can serve requests."""
    data_ok = DATA_DIR.exists() and DATA_DIR.is_dir()
    return {
        "status": "ok" if data_ok else "degraded",
        "version": __version__,
        "data_dir_ok": data_ok,
        **runtime.health(),
    }


@router.get("/serial/ports")
def serial_ports():
    from backend.app.firmware_upload import guess_esp32_port, list_serial_ports_detailed

    try:
        items = list_serial_ports_detailed()
        return {
            "ports": [p["device"] for p in items],
            "details": items,
            "recommended": guess_esp32_port(),
        }
    except Exception as exc:
        raise to_http_error(exc, action="Port scan") from exc


@router.get("/status")
def get_status():
    try:
        return runtime.get_status()
    except Exception as exc:
        raise to_http_error(exc, action="Status") from exc


@router.get("/config")
def get_config():
    return {
        "sampling_rate": config.sampling_rate,
        "highpass_hz": config.highpass_hz,
        "lowpass_hz": config.lowpass_hz,
        "delta": config.delta_band,
        "theta": config.theta_band,
        "alpha": config.alpha_band,
        "beta": config.beta_band,
        "gamma": config.gamma_band,
        "enabled_bands": sorted(get_enabled_bands()),
        "all_bands": list(ALL_BAND_KEYS),
        "window_seconds": config.window_seconds,
        "window_overlap": config.window_overlap,
        "mains_frequency": config.mains_frequency,
        "protocols": {
            name: {
                "conditions": p.conditions,
                "trials_per_condition": p.trials_per_condition,
                "trial_seconds": p.baseline_seconds + p.stimulus_seconds + p.recovery_seconds,
            }
            for name, p in PROTOCOLS.items()
        },
    }


# ---- persisted settings ------------------------------------------------------


@router.get("/settings")
def get_settings():
    return settings_store.get()


@router.put("/settings")
def put_settings(req: SettingsUpdateRequest):
    changes = req.model_dump(exclude_none=True)
    try:
        if "enabled_bands" in changes:
            changes["enabled_bands"] = sorted(set_enabled_bands(changes["enabled_bands"]))
        return settings_store.update(changes)
    except Exception as exc:
        raise to_http_error(exc, action="Settings") from exc


@router.get("/bands")
def get_bands():
    return {"enabled": sorted(get_enabled_bands()), "all": list(ALL_BAND_KEYS)}


@router.post("/bands")
def post_bands(req: BandsRequest):
    try:
        enabled = sorted(set_enabled_bands(list(req.enabled)))
        settings_store.update({"enabled_bands": enabled})
        return {"enabled": enabled}
    except ValueError as exc:
        raise to_http_error(exc, action="Bands") from exc


# ---- acquisition -------------------------------------------------------------


@router.post("/connect/serial")
def connect_serial(req: ConnectRequest):
    try:
        runtime.connect_serial(req.port)
        port = runtime.source.port if hasattr(runtime.source, "port") else config.serial_port
        settings_store.update({"serial_port": port})
        st = runtime.get_status()
        return {
            "ok": True,
            "port": port,
            "esp32_connected": True,
            "ads1015_detected": st.get("ads1015_detected"),
            "fallback_mode": st.get("fallback_mode"),
            "i2c_diag": st.get("i2c_diag", ""),
        }
    except Exception as exc:
        log.warning("Serial connect failed: %s", exc)
        raise to_http_error(exc, action="Serial connect") from exc


@router.post("/firmware/upload")
def firmware_upload(req: FirmwareUploadRequest):
    try:
        runtime.disconnect()
        return upload_esp32_firmware(req.port or config.serial_port)
    except Exception as exc:
        log.warning("Firmware upload failed: %s", exc)
        raise to_http_error(exc, action="Upload") from exc


@router.post("/connect/demo")
def connect_demo(req: DemoRequest):
    try:
        runtime.connect_demo(req.mode)
        settings_store.update({"demo_mode": req.mode})
        return {"ok": True, "mode": req.mode, "simulation_mode": True}
    except Exception as exc:
        raise to_http_error(exc, action="Demo connect") from exc


@router.post("/disconnect")
def disconnect():
    try:
        runtime.disconnect()
        return {"ok": True}
    except Exception as exc:
        raise to_http_error(exc, action="Disconnect") from exc


# ---- recording ---------------------------------------------------------------


@router.post("/recording/start")
def recording_start(req: RecordingStartRequest):
    try:
        if runtime.experiment.active:
            # The experiment owns the open recording; replacing it would drop its labels.
            raise ValueError("A guided experiment is recording — stop the experiment first")
        meta = runtime.start_recording(req.participant_alias, req.protocol, req.notes, req.test_mode)
        settings_store.update({"participant_alias": req.participant_alias})
        return meta.to_dict()
    except Exception as exc:
        raise to_http_error(exc, action="Recording start") from exc


@router.post("/recording/stop")
def recording_stop():
    try:
        if runtime.experiment.active:
            raise ValueError("A guided experiment is recording — stop the experiment first")
        if not runtime.recording.active:
            return {"ok": True, "active": False, "message": "No recording was in progress"}
        meta = runtime.recording.stop()
        if meta and meta.sample_count:
            runtime.maybe_auto_retrain()  # new labeled data -> refresh the model in the background
        if not meta:
            return {"ok": True, "active": False, "message": "Recording stopped but no session metadata"}
        payload = meta.to_dict()
        sid = payload.get("session_id")
        payload["ok"] = True
        payload["active"] = False
        if sid:
            payload["saved_csv"] = f"data/raw/{sid}.csv"
            payload["saved_json"] = f"data/raw/{sid}.json"
            payload["download_csv"] = f"/api/sessions/{sid}/download/csv"
            payload["download_json"] = f"/api/sessions/{sid}/download/json"
        return payload
    except Exception as exc:
        raise to_http_error(exc, action="Recording stop") from exc


@router.post("/recording/label")
def recording_label(req: RecordingLabelRequest):
    try:
        label = runtime.set_recording_label(req.label)
        return {"label": label}
    except Exception as exc:
        raise to_http_error(exc, action="Recording label") from exc


@router.post("/recording/period")
def recording_period(req: RecordingPeriodRequest):
    """Mark the start of a study period; an empty period ends the current one."""
    try:
        return {"period": req.period, "periods": runtime.recording.set_period(req.period)}
    except Exception as exc:
        raise to_http_error(exc, action="Recording period") from exc


@router.post("/testwave")
def test_wave(req: TestWaveRequest):
    try:
        runtime.set_test_wave(req.on)
        return {"ok": True, "on": req.on}
    except Exception as exc:
        raise to_http_error(exc, action="Test wave") from exc


# ---- sessions ----------------------------------------------------------------


@router.get("/sessions")
def list_sessions():
    try:
        return runtime.recording.list_sessions()
    except Exception as exc:
        raise to_http_error(exc, action="Sessions list") from exc


@router.get("/sessions/training")
def sessions_training():
    from backend.app.ml.session_labels import list_sessions_for_training

    try:
        return list_sessions_for_training()
    except Exception as exc:
        raise to_http_error(exc, action="Sessions training") from exc


def _export_response(ids: list[str]) -> Response:
    body = runtime.recording.export_zip(ids)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    name = f"neuro_sessions_{stamp}.zip" if len(ids) > 1 else f"{ids[0]}.zip"
    return Response(
        content=body,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/sessions/export")
def export_sessions(req: SessionExportRequest):
    """ZIP of the selected sessions (CSV, metadata, experiment summary)."""
    try:
        return _export_response(list(dict.fromkeys(req.session_ids)))
    except Exception as exc:
        raise to_http_error(exc, action="Export") from exc


@router.get("/sessions/export")
def export_sessions_get(ids: str = Query(..., max_length=20000, description="Comma-separated session ids")):
    """Same as POST, for plain download links (``?ids=a,b,c``)."""
    try:
        req = SessionExportRequest(session_ids=[s for s in ids.split(",") if s])
    except Exception as exc:
        raise HTTPException(status_code=422, detail="ids must be comma-separated session ids") from exc
    return export_sessions(req)


@router.get("/sessions/{session_id}")
def get_session(session_id: SessionId):
    from backend.app.ml.session_labels import session_training_row

    try:
        return session_training_row(session_id)
    except Exception as exc:
        raise to_http_error(exc, action="Session") from exc


@router.get("/sessions/{session_id}/signal-check")
def session_signal_check(session_id: SessionId):
    """Does this saved recording, old or new, repeat every fixed number of samples?"""
    try:
        path = session_csv_path(session_id)
        if not path.exists():
            raise FileNotFoundError(f"Session not found: {session_id}")
        return {"session_id": session_id, **check_csv_repetition(path)}
    except Exception as exc:
        raise to_http_error(exc, action="Signal check") from exc


@router.patch("/sessions/{session_id}")
def update_session(session_id: SessionId, req: SessionUpdateRequest):
    try:
        return runtime.recording.update_metadata(session_id, req.model_dump(exclude_none=True))
    except Exception as exc:
        raise to_http_error(exc, action="Update session") from exc


@router.delete("/sessions/{session_id}")
def delete_session(session_id: SessionId):
    try:
        if runtime.recording.active and runtime.recording.session_id == session_id:
            raise ValueError("Stop the recording before deleting it")
        if runtime.playback_mode and getattr(runtime.playback, "session_id", None) == session_id:
            runtime.disconnect()
        runtime.recording.delete_session(session_id)
        return {"ok": True, "session_id": session_id}
    except Exception as exc:
        raise to_http_error(exc, action="Delete session") from exc


@router.get("/sessions/{session_id}/summary")
def session_summary(session_id: SessionId):
    """Per-trial / per-condition results of the guided experiment in this session."""
    try:
        return load_summary(session_id)
    except Exception as exc:
        raise to_http_error(exc, action="Session summary") from exc


@router.get("/sessions/{session_id}/download/csv")
def download_session_csv(session_id: SessionId):
    try:
        path = session_csv_path(session_id)
        if not path.exists():
            raise FileNotFoundError(f"Session not found: {session_id}")
        return FileResponse(path, filename=f"{session_id}.csv", media_type="text/csv")
    except Exception as exc:
        raise to_http_error(exc, action="Download") from exc


@router.get("/sessions/{session_id}/download/json")
def download_session_json(session_id: SessionId):
    from backend.app.ml.session_labels import session_training_row

    try:
        path = session_meta_path(session_id)
        if path.exists():
            return FileResponse(path, filename=f"{session_id}.json", media_type="application/json")
        csv_path = session_csv_path(session_id)
        if not csv_path.exists():
            raise FileNotFoundError(f"Session not found: {session_id}")
        body = json.dumps(session_training_row(session_id), indent=2)
        return Response(
            content=body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{session_id}.json"'},
        )
    except Exception as exc:
        raise to_http_error(exc, action="Download") from exc


@router.get("/sessions/{session_id}/download")
def download_session(session_id: SessionId):
    return download_session_csv(session_id)


# ---- playback / compare --------------------------------------------------------


@router.post("/playback/load")
def playback_load(req: PlaybackRequest):
    try:
        sid = req.session_id
        if not (RAW_DIR / f"{sid}.csv").exists():
            raise FileNotFoundError(f"No recording file for session {sid}")
        snapshot = runtime.connect_playback(sid)
        return {"ok": True, "playback_mode": True, "session_id": sid, **snapshot}
    except Exception as exc:
        raise to_http_error(exc, action="Playback") from exc


@router.post("/playback/pause")
def playback_pause():
    if runtime.playback:
        runtime.playback.pause()
    return {"ok": True, "paused": True}


@router.post("/playback/resume")
def playback_resume():
    if runtime.playback:
        runtime.playback.resume()
    return {"ok": True, "paused": False}


@router.get("/reference-cases")
def reference_cases():
    from backend.app.ml.reference_cases import DISCLAIMER, list_case_catalog, schedule_reference_cases

    schedule_reference_cases()
    return {"disclaimer": DISCLAIMER, "cases": list_case_catalog()}


@router.post("/compare/start")
def compare_start(req: PlaybackRequest):
    try:
        sid = req.session_id
        if not session_exists(sid):
            raise FileNotFoundError(f"No recording file for session {sid}")
        snapshot = runtime.start_compare_playback(sid)
        return {"ok": True, "session_id": sid, "compare": snapshot}
    except Exception as exc:
        raise to_http_error(exc, action="Compare start") from exc


@router.post("/compare/stop")
def compare_stop():
    runtime.stop_compare_playback()
    return {"ok": True}


# ---- experiments ---------------------------------------------------------------


@router.get("/experiment/protocols")
def experiment_protocols():
    return {
        name: {
            "conditions": p.conditions,
            "trials_per_condition": p.trials_per_condition,
            "baseline_seconds": p.baseline_seconds,
            "stimulus_seconds": p.stimulus_seconds,
            "recovery_seconds": p.recovery_seconds,
            "total_trials": min(
                len(p.conditions) * p.trials_per_condition,
                MAX_EXPERIMENT_TRIALS,
            ),
            "trial_cap": MAX_EXPERIMENT_TRIALS,
            "total_seconds": min(
                len(p.conditions) * p.trials_per_condition,
                MAX_EXPERIMENT_TRIALS,
            )
            * (p.baseline_seconds + p.stimulus_seconds + p.recovery_seconds),
        }
        for name, p in PROTOCOLS.items()
    }


@router.post("/experiment/start")
def experiment_start(req: ExperimentStartRequest):
    try:
        state = runtime.start_experiment(req.protocol, req.participant_alias, req.test_mode)
        settings_store.update({"participant_alias": req.participant_alias, "default_protocol": req.protocol})
        return state
    except Exception as exc:
        raise to_http_error(exc, action="Experiment start") from exc


@router.post("/experiment/stop")
def experiment_stop():
    try:
        return runtime.stop_experiment()
    except Exception as exc:
        raise to_http_error(exc, action="Experiment stop") from exc


@router.get("/experiment/summary")
def experiment_summary():
    """Trial results of the running experiment, or of the last one that finished."""
    return runtime.get_experiment_summary()


@router.post("/events")
def add_event(req: EventRequest):
    try:
        ev = runtime.experiment.marker_store.add(
            req.stimulus_type,
            req.trial_id,
            runtime.recording.session_id or runtime.experiment.session_id or "manual",
            req.phase,
            _clean_text(req.instruction),
        )
        return asdict(ev)
    except Exception as exc:
        raise to_http_error(exc, action="Event") from exc


# ---- models ----------------------------------------------------------------------


def _read_model_metadata() -> Optional[dict]:
    meta_path = MODELS_DIR / "model_metadata.json"
    if not meta_path.exists():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.error("Model metadata unreadable: %s", exc)
        raise HTTPException(status_code=500, detail="Model metadata file is corrupt — retrain the model") from exc


@router.get("/models")
def get_models():
    meta = _read_model_metadata()
    if meta is None:
        return {"trained": False}
    return {"trained": True, "metadata": meta}


@router.post("/models/train/start")
def train_models_start(req: TrainRequest | None = None):
    """Start training in the background; poll ``/models/train/status``."""
    body = req or TrainRequest()
    return runtime.trainer.start(
        session_ids=body.session_ids or None,
        session_labels=dict(body.labels) or None,
        allow_synthetic=body.allow_synthetic,
    )


@router.get("/models/train/status")
def train_models_status():
    return runtime.trainer.status()


@router.get("/models/history")
def model_history():
    from backend.app.ml.train import read_history

    return {"history": read_history()}


@router.post("/models/train")
def train_models(req: TrainRequest | None = None):
    try:
        body = req or TrainRequest()
        result = train_and_select(
            session_ids=body.session_ids or None,
            session_labels=dict(body.labels) or None,
            allow_synthetic=body.allow_synthetic,
        )
        runtime.inference._load_model()
        log.info("Model trained (%s)", (result.get("metadata") or {}).get("data_source", "?"))
        return result
    except Exception as exc:
        log.warning("Model training failed: %s", exc)
        raise to_http_error(exc, action="Model training") from exc


@router.get("/models/metrics")
def model_metrics():
    meta = _read_model_metadata()
    if meta is None:
        raise to_http_error(ValueError("No trained model"), action="Model metrics")
    return meta


# ---- hardware ---------------------------------------------------------------------


@router.post("/buzzer/test")
def buzzer_test():
    """Hold GPIO26 HIGH ~3 s so the buzzer and a voltmeter can verify wiring."""
    runtime.hold_buzzer_test(3.0)
    return {"ok": True, "hardware": runtime._hardware_source() is not None}


class BuzzerPulseRequest(_Strict):
    beeps: int = Field(default=1, ge=1, le=3)


@router.post("/buzzer/pulse")
def buzzer_pulse(req: BuzzerPulseRequest):
    """Rate-limited cue beep for the dino game (obstacle distance)."""
    fired = runtime.pulse_buzzer_game(req.beeps)
    return {"ok": fired, "hardware": runtime._hardware_source() is not None}
