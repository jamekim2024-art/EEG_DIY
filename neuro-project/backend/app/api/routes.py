"""REST API routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter
from fastapi.responses import FileResponse

from backend.app.api.errors import to_http_error
from backend.app.config import RAW_DIR, config
from backend.app.signal_processing.band_settings import ALL_BAND_KEYS, get_enabled_bands, set_enabled_bands
from backend.app.firmware_upload import FirmwareUploadError, upload_esp32_firmware
from backend.app.ml.train import train_and_select
from backend.app.service import runtime
from pydantic import BaseModel

router = APIRouter(prefix="/api")


class ConnectRequest(BaseModel):
    port: Optional[str] = None


class FirmwareUploadRequest(BaseModel):
    port: Optional[str] = None


class DemoRequest(BaseModel):
    mode: str = "alpha"


class RecordingStartRequest(BaseModel):
    participant_alias: str = "anonymous"
    protocol: str = "manual"
    notes: str = ""


class ExperimentStartRequest(BaseModel):
    protocol: str = "eyes_open_vs_closed"


class EventRequest(BaseModel):
    stimulus_type: str
    trial_id: str = "manual"
    phase: str = "stimulus"
    instruction: str = ""


class BandsRequest(BaseModel):
    enabled: list[str]


class RecordingLabelRequest(BaseModel):
    label: str


class PlaybackRequest(BaseModel):
    session_id: str


class TrainRequest(BaseModel):
    session_ids: list[str] = []
    labels: dict[str, str] = {}
    allow_synthetic: bool = False


@router.get("/serial/ports")
def serial_ports():
    from backend.app.firmware_upload import guess_esp32_port, list_serial_ports_detailed

    items = list_serial_ports_detailed()
    return {
        "ports": [p["device"] for p in items],
        "details": items,
        "recommended": guess_esp32_port(),
    }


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
    }


@router.get("/bands")
def get_bands():
    return {"enabled": sorted(get_enabled_bands()), "all": list(ALL_BAND_KEYS)}


@router.post("/bands")
def post_bands(req: BandsRequest):
    try:
        enabled = set_enabled_bands(req.enabled)
        return {"enabled": sorted(enabled)}
    except ValueError as exc:
        raise to_http_error(exc, action="Bands") from exc


@router.post("/connect/serial")
def connect_serial(req: ConnectRequest):
    try:
        runtime.connect_serial(req.port)
        return {
            "ok": True,
            "port": runtime.source.port if hasattr(runtime.source, "port") else config.serial_port,
            "esp32_connected": True,
        }
    except Exception as exc:
        raise to_http_error(exc, action="Serial connect") from exc


@router.post("/firmware/upload")
def firmware_upload(req: FirmwareUploadRequest):
    try:
        runtime.disconnect()
        return upload_esp32_firmware(req.port or config.serial_port)
    except FirmwareUploadError as exc:
        raise to_http_error(exc, action="Upload") from exc
    except Exception as exc:
        raise to_http_error(exc, action="Upload") from exc


@router.post("/connect/demo")
def connect_demo(req: DemoRequest):
    try:
        runtime.connect_demo(req.mode)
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


@router.post("/recording/start")
def recording_start(req: RecordingStartRequest):
    try:
        meta = runtime.recording.start(req.participant_alias, req.protocol, req.notes)
        return meta.to_dict()
    except Exception as exc:
        raise to_http_error(exc, action="Recording start") from exc


@router.post("/recording/stop")
def recording_stop():
    try:
        if not runtime.recording.active:
            return {"ok": True, "active": False, "message": "No recording was in progress"}
        meta = runtime.recording.stop()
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


def _safe_session_id(session_id: str) -> str:
    import re

    if not re.fullmatch(r"[a-zA-Z0-9_-]+", session_id or ""):
        raise ValueError("Invalid session id")
    return session_id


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


@router.get("/sessions/{session_id}")
def get_session(session_id: str):
    from backend.app.ml.session_labels import session_training_row

    try:
        sid = _safe_session_id(session_id)
        return session_training_row(sid)
    except FileNotFoundError as exc:
        raise to_http_error(exc, action="Session") from exc
    except Exception as exc:
        raise to_http_error(exc, action="Session") from exc


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    try:
        sid = _safe_session_id(session_id)
        if runtime.playback_mode and getattr(runtime.playback, "session_id", None) == sid:
            runtime.disconnect()
        runtime.recording.delete_session(sid)
        return {"ok": True, "session_id": sid}
    except Exception as exc:
        raise to_http_error(exc, action="Delete session") from exc


@router.get("/sessions/{session_id}/download/csv")
def download_session_csv(session_id: str):
    try:
        sid = _safe_session_id(session_id)
        path = RAW_DIR / f"{sid}.csv"
        if not path.exists():
            raise FileNotFoundError(f"Session not found: {sid}")
        return FileResponse(path, filename=f"{sid}.csv", media_type="text/csv")
    except Exception as exc:
        raise to_http_error(exc, action="Download") from exc


@router.get("/sessions/{session_id}/download/json")
def download_session_json(session_id: str):
    import json

    from fastapi.responses import Response

    from backend.app.ml.session_labels import session_training_row

    try:
        sid = _safe_session_id(session_id)
        path = RAW_DIR / f"{sid}.json"
        if path.exists():
            return FileResponse(path, filename=f"{sid}.json", media_type="application/json")
        csv_path = RAW_DIR / f"{sid}.csv"
        if not csv_path.exists():
            raise FileNotFoundError(f"Session not found: {sid}")
        summary = session_training_row(sid)
        body = json.dumps(summary, indent=2)
        return Response(
            content=body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{sid}.json"'},
        )
    except Exception as exc:
        raise to_http_error(exc, action="Download") from exc


@router.get("/sessions/{session_id}/download")
def download_session(session_id: str):
    return download_session_csv(session_id)


@router.post("/playback/load")
def playback_load(req: PlaybackRequest):
    try:
        sid = _safe_session_id(req.session_id)
        csv_path = RAW_DIR / f"{sid}.csv"
        if not csv_path.exists():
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


@router.post("/compare/start")
def compare_start(req: PlaybackRequest):
    try:
        sid = _safe_session_id(req.session_id)
        csv_path = RAW_DIR / f"{sid}.csv"
        if not csv_path.exists():
            raise FileNotFoundError(f"No recording file for session {sid}")
        snapshot = runtime.start_compare_playback(sid)
        return {"ok": True, "session_id": sid, "compare": snapshot}
    except Exception as exc:
        raise to_http_error(exc, action="Compare start") from exc


@router.post("/compare/stop")
def compare_stop():
    runtime.stop_compare_playback()
    return {"ok": True}


@router.post("/experiment/start")
def experiment_start(req: ExperimentStartRequest):
    try:
        runtime.experiment.start(req.protocol, runtime.recording.session_id)
        return runtime.experiment.get_state()
    except Exception as exc:
        raise to_http_error(exc, action="Experiment start") from exc


@router.post("/experiment/stop")
def experiment_stop():
    try:
        runtime.experiment.stop()
        return runtime.experiment.get_state()
    except Exception as exc:
        raise to_http_error(exc, action="Experiment stop") from exc


@router.post("/events")
def add_event(req: EventRequest):
    try:
        ev = runtime.experiment.marker_store.add(
            req.stimulus_type,
            req.trial_id,
            runtime.recording.session_id or runtime.experiment.session_id or "manual",
            req.phase,
            req.instruction,
        )
        from dataclasses import asdict

        return asdict(ev)
    except Exception as exc:
        raise to_http_error(exc, action="Event") from exc


@router.get("/models")
def get_models():
    from backend.app.config import MODELS_DIR

    meta_path = MODELS_DIR / "model_metadata.json"
    if not meta_path.exists():
        return {"trained": False}
    import json

    return {"trained": True, "metadata": json.loads(meta_path.read_text(encoding="utf-8"))}


@router.post("/models/train")
def train_models(req: TrainRequest | None = None):
    try:
        body = req or TrainRequest()
        result = train_and_select(
            session_ids=body.session_ids or None,
            session_labels=body.labels or None,
            allow_synthetic=body.allow_synthetic,
        )
        runtime.inference._load_model()
        return result
    except Exception as exc:
        raise to_http_error(exc, action="Model training") from exc


@router.get("/models/metrics")
def model_metrics():
    from backend.app.config import MODELS_DIR
    import json

    meta_path = MODELS_DIR / "model_metadata.json"
    if not meta_path.exists():
        raise to_http_error(ValueError("No trained model"), action="Model metrics")
    return json.loads(meta_path.read_text(encoding="utf-8"))
