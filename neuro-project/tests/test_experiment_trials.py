import time

import pytest

from backend.app.experiments import manager as mgr_mod
from backend.app.experiments.manager import ExperimentManager
from backend.app.experiments.protocols import MAX_EXPERIMENT_TRIALS, PROTOCOLS, ProtocolConfig


@pytest.fixture
def fast_protocol(monkeypatch):
    p = ProtocolConfig("fast", 0.05, 0.05, 0.05, 1, ["EYES_OPEN", "EYES_CLOSED", "BLINK"])
    monkeypatch.setitem(mgr_mod.PROTOCOLS, "fast", p)
    return p


def _wait_done(m, timeout=5.0):
    end = time.time() + timeout
    while m.active and time.time() < end:
        time.sleep(0.02)


def test_trials_report_phases_and_markers(fast_protocol):
    phases = []
    m = ExperimentManager(on_phase=lambda ph, cond, tid: phases.append((ph, cond)))
    m.start("fast")
    _wait_done(m)
    assert not m.active
    assert m.get_state()["trials_completed"] == 3
    stim = [c for ph, c in phases if ph == "stimulus"]
    assert sorted(stim) == ["BLINK", "EYES_CLOSED", "EYES_OPEN"]
    assert phases[-1][0] == "done"
    events = m.get_state()["events"]
    assert len(events) == 9  # baseline + stimulus + recovery per trial
    assert {e["phase"] for e in events} == {"baseline", "stimulus", "recovery"}


def test_stop_notifies_and_unknown_protocol_rejected(fast_protocol):
    phases = []
    m = ExperimentManager(on_phase=lambda ph, cond, tid: phases.append(ph))
    with pytest.raises(ValueError):
        m.start("nope")
    m.start("eyes_open_vs_closed")
    time.sleep(0.05)
    m.stop()
    assert phases[-1] == "stopped" and not m.active


def test_all_protocols_registered():
    assert {"eyes_open_vs_closed", "blink_response", "all_states"} <= set(PROTOCOLS)


def test_protocol_schedule_capped_at_twenty_trials(monkeypatch):
    p = PROTOCOLS["eyes_open_vs_closed"]
    assert p.trials_per_condition * len(p.conditions) <= MAX_EXPERIMENT_TRIALS
    fast = ProtocolConfig(
        "eyes_open_vs_closed",
        0.05,
        0.05,
        0.05,
        p.trials_per_condition,
        list(p.conditions),
    )
    monkeypatch.setitem(mgr_mod.PROTOCOLS, "eyes_open_vs_closed", fast)
    m = ExperimentManager(on_phase=lambda ph, cond, tid: None)
    m.start("eyes_open_vs_closed")
    _wait_done(m, timeout=15)
    assert m.get_state()["trials_completed"] == MAX_EXPERIMENT_TRIALS
    assert m.get_state()["total_trials_planned"] == MAX_EXPERIMENT_TRIALS
    trials = m.get_state()["trials"]
    assert len(trials) == MAX_EXPERIMENT_TRIALS
    assert [t["trial_number"] for t in trials] == list(range(1, MAX_EXPERIMENT_TRIALS + 1))


def test_runtime_labels_samples_and_cues(fast_protocol, monkeypatch):
    from backend.app.service import NeuroRuntime

    rt = NeuroRuntime()
    labels = []
    beeps = []
    monkeypatch.setattr(rt, "pulse_buzzer", lambda n=1: beeps.append(n))
    retrains = []
    monkeypatch.setattr(rt.trainer, "request_auto_retrain", lambda: retrains.append(1))
    from backend.app.storage.settings_store import settings_store

    monkeypatch.setattr(settings_store, "get", lambda: {"auto_retrain": True})
    orig = rt._on_experiment_phase

    def spy(phase, cond, tid):
        orig(phase, cond, tid)
        labels.append((phase, rt.recording_label))

    rt.experiment.on_phase = spy
    rt.start_experiment("fast", "P01", test_mode=True)
    assert rt.recording.active
    sid = rt.recording.session_id
    _wait_done(rt.experiment)
    time.sleep(0.05)
    for phase, label in labels:
        if phase == "baseline":
            assert label == "REST"
        elif phase in ("recovery", "done"):
            assert label == ""
    assert {lb for ph, lb in labels if ph == "stimulus"} == {"EYES_OPEN", "EYES_CLOSED", "BLINK"}
    assert beeps.count(1) == 3 and beeps.count(2) == 3 and beeps[-1] == 3
    assert not rt.recording.active  # auto-started recording is closed at the end
    assert retrains == [1]  # new labeled data triggers one background retrain
    rt.recording.delete_session(sid)
