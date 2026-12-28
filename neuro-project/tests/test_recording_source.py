"""Recording refusal, the source field, old files, periods and the repetition check."""

from __future__ import annotations

import csv
import json
import time

import numpy as np
import pytest

from backend.app.acquisition.parser import Sample, parse_firmware_diag
from backend.app.acquisition.serial_reader import SerialADS1015Source
from backend.app.acquisition.signal_source import ADS1015, TEST_WAVE, UNKNOWN, find_repeat_period
from backend.app.config import RAW_DIR, config
from backend.app.ml.dataset import _is_generated_signal
from backend.app.ml.session_labels import session_training_row
from backend.app.service import NeuroRuntime, RecordingRefused
from backend.app.storage.recordings import RecordingStore, check_csv_repetition


def old_test_wave(n: int) -> np.ndarray:
    """fallbackSample() at tag study-version."""
    phase = 2 * np.pi * ((np.arange(n) + 1) % 50) / 50
    return 1.65 + 0.12 * np.sin(phase) + 0.06 * np.sin(2 * phase) + 0.04 * np.sin(0.6 * phase)


class FakePort:
    """Stands in for the USB port: lines go in, commands come out."""

    in_waiting = 1
    is_open = True

    def __init__(self):
        self.lines: list[str] = []
        self.sent: list[str] = []

    def write(self, data: bytes) -> int:
        self.sent.append(data.decode().strip())
        return len(data)

    def flush(self): ...

    def close(self): ...


@pytest.fixture
def rig():
    """A runtime fed through the real parser and diagnostics code, without hardware."""
    rt = NeuroRuntime()
    src = SerialADS1015Source("COM_TEST", 460800, rt.buffer)
    src._ser = FakePort()
    src.stats.connected = True
    rt.source = src
    src.on_sample = rt.on_sample_for_recording

    def say(line: str) -> None:
        src._apply_diag(parse_firmware_diag(line))

    def sample(i: int, v: float) -> None:
        s = Sample(i * 2000, round(v / 4.096 * 2048), v, False, source=src.stats.signal_source)
        src.stats.last_sample_at = time.time()
        rt.on_sample_for_recording(s)

    rt.say, rt.sample = say, sample
    sids: list[str] = []
    rt.sids = sids
    yield rt
    rt.recording.stop()
    for sid in sids:
        for ext in ("csv", "json"):
            (RAW_DIR / f"{sid}.{ext}").unlink(missing_ok=True)


def _saved(sid: str):
    with open(RAW_DIR / f"{sid}.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows, json.loads((RAW_DIR / f"{sid}.json").read_text(encoding="utf-8"))


# ---- refusal ------------------------------------------------------------------


@pytest.mark.parametrize(
    "line,reason",
    [
        ("# mode=no_adc", "ADS1015 is missing"),
        ("# status ads=0 testwave=0 lead=0", "ADS1015 is missing"),
        ("# mode=test_wave", "test wave"),
        ("# status ads=1 testwave=1 lead=0", "test wave"),
        ("# heartbeat samples=2500 mode=fallback", "test wave"),  # firmware used in the study
    ],
)
def test_refused_without_a_real_signal(rig, line, reason):
    rig.say(line)
    with pytest.raises(RecordingRefused, match=reason):
        rig.start_recording("P01")
    assert not rig.recording.active


def test_refused_until_firmware_reports_its_mode_and_without_a_device(rig):
    with pytest.raises(RecordingRefused, match="not confirmed"):
        rig.start_recording("P01")
    rig.source = None
    with pytest.raises(RecordingRefused, match="not connected"):
        rig.start_recording("P01")


def test_guided_experiment_is_refused_too(rig):
    rig.say("# mode=no_adc")
    with pytest.raises(RecordingRefused):
        rig.start_experiment("blink_response", "P01")
    assert not rig.experiment.active and not rig.recording.active


@pytest.mark.parametrize("line", ["# mode=test_wave", "# mode=no_adc"])
def test_running_recording_stops_and_keeps_only_real_rows(rig, line):
    rig.say("# mode=ads addr=0x48")
    sid = rig.start_recording("P01").session_id
    rig.sids.append(sid)
    for i in range(10):
        rig.sample(i, 1.6 + i / 100)
    rig.say(line)
    rig.sample(10, 1.7)  # arrives before the recording is closed
    rig.enforce_recording_source()
    assert not rig.recording.active
    assert "Recording stopped" in rig.recording_alert
    rows, meta = _saved(sid)
    assert len(rows) == 10 and {r["source"] for r in rows} == {ADS1015}
    assert meta["signal_source"] == ADS1015 and meta["stop_reason"]


def test_running_recording_stops_when_samples_stop_arriving(rig):
    rig.say("# mode=ads addr=0x48")
    rig.sids.append(rig.start_recording("P01").session_id)
    rig.sample(0, 1.6)
    rig.enforce_recording_source()
    assert rig.recording.active
    rig._recording_started_at -= 10
    rig.source.stats.last_sample_at -= 10
    rig.enforce_recording_source()
    assert not rig.recording.active and "No samples" in rig.recording_alert


def test_names_are_refused(rig):
    rig.say("# mode=ads addr=0x48")
    for bad in ("", "anonymous", "somebody", "P 01"):
        with pytest.raises(ValueError, match="participant code"):
            rig.start_recording(bad)


# ---- source field ---------------------------------------------------------------


def test_test_mode_records_source_mode_rate_and_warning(rig):
    rig.say("# mode=test_wave")
    sid = rig.start_recording("p1", test_mode=True).session_id
    rig.sids.append(sid)
    for i, v in enumerate(old_test_wave(2000)):
        rig.sample(i, float(v))
    rig.enforce_recording_source()
    assert rig.recording.active  # test mode is allowed to continue
    rig.recording.stop()
    rows, meta = _saved(sid)
    assert {r["source"] for r in rows} == {TEST_WAVE}
    assert meta["signal_source"] == TEST_WAVE and meta["firmware_mode"] == "test_wave"
    assert meta["test_mode"] is True and meta["participant_alias"] == "P1"
    assert meta["measured_sample_rate_hz"] == 500.0
    assert meta["warnings"][0]["period_samples"] == 50
    assert _is_generated_signal(sid)  # not used for automatic training


def test_measured_rate_is_not_the_nominal_rate_and_survives_clock_wrap(rig):
    rig.say("# mode=ads addr=0x48")
    sid = rig.start_recording("P01").session_id
    rig.sids.append(sid)
    start = (1 << 32) - 50 * 2257
    for i in range(200):
        rig.on_sample_for_recording(Sample((start + i * 2257) % (1 << 32), 800, 1.6, False, source=ADS1015))
    rig.recording.stop()
    assert _saved(sid)[1]["measured_sample_rate_hz"] == pytest.approx(443.07, abs=0.01)


def test_periods_have_start_and_end(rig):
    with pytest.raises(ValueError):
        rig.recording.set_period("baseline")
    rig.say("# mode=ads addr=0x48")
    sid = rig.start_recording("P01").session_id
    rig.sids.append(sid)
    for n, label in enumerate(("baseline", "after_condition", "after_nap")):
        rig.recording.set_period(label)
        for i in range(5):
            rig.sample(n * 5 + i, 1.6 + i / 10)
    with pytest.raises(ValueError):
        rig.recording.set_period("lunch")
    rig.recording.stop()
    rows, meta = _saved(sid)
    assert [r["period"] for r in rows] == ["baseline"] * 5 + ["after_condition"] * 5 + ["after_nap"] * 5
    assert [(p["label"], p["start_sample"], p["end_sample"]) for p in meta["periods"]] == [
        ("baseline", 0, 5),
        ("after_condition", 5, 10),
        ("after_nap", 10, 15),
    ]
    assert all(p["started_at"] <= p["ended_at"] for p in meta["periods"])


# ---- old files --------------------------------------------------------------------


def test_old_files_load_with_unknown_source():
    from backend.app.acquisition.playback_source import FilePlaybackSource
    from backend.app.acquisition.sample_buffer import SampleBuffer

    sid = "oldFormat1"
    head = "timestamp_device_us,timestamp_host,raw_adc,voltage,lead_off,session_id,trial_id,stimulus_id,stimulus_label\n"
    body = "".join(f"{i * 2000},1.0,{int(v * 500)},{v:.6f},0,{sid},,,\n" for i, v in enumerate(old_test_wave(1000)))
    (RAW_DIR / f"{sid}.csv").write_text(head + body, encoding="utf-8")
    (RAW_DIR / f"{sid}.json").write_text(
        json.dumps({"session_id": sid, "participant_alias": "subject_a", "sample_count": 1000}), encoding="utf-8"
    )
    try:
        listed = next(m for m in RecordingStore().list_sessions() if m["session_id"] == sid)
        assert listed["signal_source"] == UNKNOWN and listed["measured_sample_rate_hz"] is None
        assert session_training_row(sid)["signal_source"] == UNKNOWN
        assert not _is_generated_signal(sid)
        pb = FilePlaybackSource(sid, SampleBuffer())
        pb.load()
        assert pb.recorded_source == UNKNOWN
        check = check_csv_repetition(RAW_DIR / f"{sid}.csv")
        assert check == {"windows_checked": 1, "windows_repeating": 1, "period_samples": 50}
    finally:
        for ext in ("csv", "json"):
            (RAW_DIR / f"{sid}.{ext}").unlink(missing_ok=True)


# ---- repetition check ----------------------------------------------------------------


def test_old_test_wave_repeats_every_50_samples():
    v = old_test_wave(1000)
    assert find_repeat_period(v) == 50
    counts = np.round(v / 4.096 * 2048)  # as printed by the firmware
    assert find_repeat_period(counts * 0.002) == 50


def test_other_signals_do_not_trigger():
    rng = np.random.default_rng(1)
    noise = rng.normal(size=1000)
    t = np.arange(1000) / 500
    # Alpha-like rhythm whose frequency and size wander, as in a living signal.
    drift = np.cumsum(rng.normal(0, 0.05, 1000))
    alpha = (1 + 0.3 * np.sin(2 * np.pi * 0.4 * t)) * np.sin(2 * np.pi * 10 * t + drift) + 0.3 * noise
    assert find_repeat_period(noise) is None
    assert find_repeat_period(alpha) is None
    assert find_repeat_period(np.cumsum(noise)) is None
    assert find_repeat_period(np.linspace(0, 1, 1000)) is None
    assert find_repeat_period(np.full(1000, 1.65)) is None
    assert find_repeat_period([]) is None


# ---- firmware lines and commands --------------------------------------------------------


def test_missing_converter_is_not_called_test_wave():
    d = parse_firmware_diag("# ERROR: ADS1015 not found - no samples are sent. Check VDD=3V3")
    assert d == {"ads_detected": False}
    assert parse_firmware_diag("# mode=no_adc") == {"ads_detected": False, "fallback_mode": False}


def test_test_wave_command_and_baud(rig):
    rig.set_test_wave(True)
    rig.set_test_wave(False)
    assert rig.source._ser.sent == ["# cmd testwave on", "# cmd testwave off"]
    firmware = (config_root() / "firmware/esp32/src/main.cpp").read_text(encoding="utf-8")
    assert f"SERIAL_BAUD = {config.serial_baud};" in firmware


def config_root():
    from pathlib import Path

    return Path(__file__).resolve().parents[1]
