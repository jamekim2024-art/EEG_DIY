"""HTTP-level tests: validation, health, settings, sessions, experiment summary."""

from __future__ import annotations

import io
import json
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend.app.config import DATA_DIR, EXPERIMENTS_DIR, RAW_DIR
from backend.app.experiments import manager as mgr_mod
from backend.app.experiments.protocols import ProtocolConfig
from backend.app.main import app
from backend.app.service import runtime


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _make_session(sid: str, alias: str = "anon") -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / f"{sid}.csv").write_text(
        "timestamp_device_us,timestamp_host,raw_adc,voltage,lead_off,session_id,trial_id,stimulus_id,stimulus_label\n"
        f"1,1.0,100,1.65,0,{sid},,,EYES_OPEN\n",
        encoding="utf-8",
    )
    (RAW_DIR / f"{sid}.json").write_text(
        json.dumps({"session_id": sid, "participant_alias": alias, "notes": ""}), encoding="utf-8"
    )


def test_data_dir_is_isolated():
    assert "neuro-test-data-" in str(DATA_DIR)


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert {"version", "uptime_s", "analysis_thread_alive", "model_loaded"} <= set(body)


@pytest.mark.parametrize(
    "path,body",
    [
        ("/api/connect/demo", {"mode": "not-a-mode"}),
        ("/api/connect/serial", {"port": "COM5; rm -rf /"}),
        ("/api/recording/label", {"label": "SLEEPING"}),
        ("/api/bands", {"enabled": []}),
        ("/api/bands", {"enabled": ["alpha", "kappa"]}),
        ("/api/experiment/start", {"protocol": "nope"}),
        ("/api/playback/load", {"session_id": "../../etc/passwd"}),
        ("/api/recording/start", {"participant_alias": "x" * 65}),
        ("/api/recording/start", {}),
        ("/api/recording/start", {"participant_alias": ""}),
        ("/api/recording/start", {"participant_alias": "anonymous"}),
        ("/api/experiment/start", {"protocol": "blink_response"}),
        ("/api/recording/period", {"period": "lunch"}),
        ("/api/events", {"stimulus_type": "WHATEVER"}),
        ("/api/models/train", {"labels": {"abc": "NOT_A_LABEL"}}),
        ("/api/connect/demo", {"mode": "alpha", "unexpected": 1}),
    ],
)
def test_invalid_input_rejected(client, path, body):
    assert client.post(path, json=body).status_code == 422


def test_path_traversal_session_id_rejected(client):
    assert client.get("/api/sessions/..%2F..%2Fsecret/download/csv").status_code in (404, 422)
    assert client.get("/api/sessions/bad.id").status_code == 422


def test_settings_persist_and_bands(client):
    r = client.put("/api/settings", json={"participant_alias": "  p07 ", "enabled_bands": ["alpha", "theta"]})
    assert r.status_code == 200
    assert r.json()["participant_alias"] == "P07"
    assert client.get("/api/bands").json()["enabled"] == ["alpha", "theta"]
    saved = json.loads((DATA_DIR / "settings.json").read_text(encoding="utf-8"))
    assert saved["enabled_bands"] == ["alpha", "theta"]
    # POST /bands also persists
    client.post("/api/bands", json={"enabled": ["alpha", "beta", "delta", "gamma", "theta"]})
    saved = json.loads((DATA_DIR / "settings.json").read_text(encoding="utf-8"))
    assert len(saved["enabled_bands"]) == 5
    assert client.put("/api/settings", json={"default_protocol": "nope"}).status_code == 422


def test_session_edit_export_delete(client):
    _make_session("apiTestA", "P01")
    _make_session("apiTestB", "P02")

    r = client.patch("/api/sessions/apiTestA", json={"participant_alias": "P03", "notes": "good run"})
    assert r.status_code == 200
    assert r.json()["participant_alias"] == "P03"
    meta = json.loads((RAW_DIR / "apiTestA.json").read_text(encoding="utf-8"))
    assert meta["notes"] == "good run"
    assert client.patch("/api/sessions/missing1", json={"notes": "x"}).status_code == 404

    r = client.post("/api/sessions/export", json={"session_ids": ["apiTestA", "apiTestB"]})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    names = set(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    assert {"apiTestA/apiTestA.csv", "apiTestA/apiTestA.json", "apiTestB/apiTestB.csv"} <= names

    r = client.get("/api/sessions/export", params={"ids": "apiTestB"})
    assert r.status_code == 200
    assert client.post("/api/sessions/export", json={"session_ids": ["nothere"]}).status_code == 404

    assert client.delete("/api/sessions/apiTestA").status_code == 200
    assert not (RAW_DIR / "apiTestA.csv").exists()
    assert client.delete("/api/sessions/apiTestA").status_code == 404


def test_cannot_delete_active_recording(client):
    meta = client.post("/api/recording/start", json={"participant_alias": "p01", "test_mode": True}).json()
    assert meta["participant_alias"] == "P01"
    sid = meta["session_id"]
    try:
        assert client.delete(f"/api/sessions/{sid}").status_code == 400
        assert client.patch(f"/api/sessions/{sid}", json={"notes": "x"}).status_code == 400
    finally:
        client.post("/api/recording/stop")


def test_experiment_summary_end_to_end(client, monkeypatch):
    fast = ProtocolConfig("fast_api", 0.05, 0.7, 0.05, 1, ["EYES_OPEN", "EYES_CLOSED"])
    monkeypatch.setitem(mgr_mod.PROTOCOLS, "fast_api", fast)
    monkeypatch.setitem(__import__("backend.app.api.routes", fromlist=["PROTOCOLS"]).PROTOCOLS, "fast_api", fast)

    assert client.post("/api/connect/demo", json={"mode": "alpha"}).status_code == 200
    try:
        r = client.post("/api/experiment/start", json={"protocol": "fast_api", "participant_alias": "P01", "test_mode": True})
        assert r.status_code == 200, r.text
        sid = r.json()["session_id"]
        end = time.time() + 10
        while runtime.experiment.active and time.time() < end:
            time.sleep(0.05)
        assert not runtime.experiment.active

        summary = client.get("/api/experiment/summary").json()
        while summary["status"] == "none" and time.time() < end:  # saved just after "active" clears
            time.sleep(0.05)
            summary = client.get("/api/experiment/summary").json()
        assert summary["status"] == "done"
        assert summary["session_id"] == sid
        assert summary["summary"]["total_trials"] == 2
        assert set(summary["summary"]["conditions"]) == {"EYES_OPEN", "EYES_CLOSED"}

        assert (EXPERIMENTS_DIR / f"{sid}_summary.json").exists()
        r = client.get(f"/api/sessions/{sid}/summary")
        assert r.status_code == 200
        # The auto-started recording was stopped and carries the summary.
        assert not runtime.recording.active
        meta = json.loads((RAW_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        assert "experiment_summary" in meta["extra"]
    finally:
        client.post("/api/disconnect")


def test_manual_recording_blocked_during_experiment(client, monkeypatch):
    slow = ProtocolConfig("slow_api", 5.0, 5.0, 5.0, 1, ["REST"])
    monkeypatch.setitem(mgr_mod.PROTOCOLS, "slow_api", slow)
    monkeypatch.setitem(__import__("backend.app.api.routes", fromlist=["PROTOCOLS"]).PROTOCOLS, "slow_api", slow)
    assert client.post("/api/experiment/start", json={"protocol": "slow_api", "participant_alias": "P01", "test_mode": True}).status_code == 200
    try:
        exp_sid = runtime.recording.session_id
        assert client.post("/api/recording/start", json={"participant_alias": "P01", "test_mode": True}).status_code == 400
        assert client.post("/api/recording/stop").status_code == 400
        assert runtime.recording.session_id == exp_sid
    finally:
        client.post("/api/experiment/stop")
    assert not runtime.recording.active


def test_lifespan_shutdown_flushes_recording():
    with TestClient(app) as c:
        sid = c.post("/api/recording/start", json={"participant_alias": "P09", "test_mode": True}).json()["session_id"]
        assert runtime.recording.active
    # Leaving the context runs the lifespan shutdown -> runtime.shutdown().
    assert not runtime.recording.active
    meta = json.loads((RAW_DIR / f"{sid}.json").read_text(encoding="utf-8"))
    assert meta["participant_alias"] == "P09" and meta["ended_at"]


def test_unknown_api_route_is_404(client):
    assert client.get("/api/does-not-exist").status_code == 404
