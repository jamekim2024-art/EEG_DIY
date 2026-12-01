import numpy as np
import pytest

from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.normalization import percent_change


def test_lead_off_artifact():
    r = detect_artifacts(np.array([1.0, 1.1]), lead_off=True)
    assert r.detected and r.artifact_type == "lead_off"


def test_percent_change():
    assert percent_change(0.29, 0.20) == pytest.approx(45.0)


def _trace(fs=500, seconds=6, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(fs * seconds)) / fs
    return 1.65 + 80e-6 * np.sin(2 * np.pi * 10 * t) + 10e-6 * rng.standard_normal(t.size)


def test_clean_biased_trace_is_not_an_artifact():
    # Regression: the 1.65 V ADC bias used to flag every window as "movement".
    r = detect_artifacts(_trace(), fs=500)
    assert not r.detected and r.artifact_type == "none"


def test_recent_blink_detected():
    x = _trace()
    x[2400:2475] += 300e-6  # 150 ms blink in the last 2 s
    r = detect_artifacts(x, fs=500)
    assert r.artifact_type == "blink_candidate" and r.blink_count == 1


def test_old_blink_expires():
    x = _trace()
    x[200:275] += 300e-6
    assert detect_artifacts(x, fs=500).artifact_type == "none"


def test_step_is_movement_not_blink():
    x = _trace()
    x[2000:2900] += 600e-6
    assert detect_artifacts(x, fs=500).artifact_type == "movement"


def test_clipping_at_rail():
    x = _trace()
    x[100:200] = 3.3
    assert detect_artifacts(x, fs=500).artifact_type == "clipping"
