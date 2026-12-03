import numpy as np
import pytest

from backend.app.acquisition.demo_source import DemoSyntheticSource
from backend.app.signal_processing.game_control import compute_control_snapshot
from backend.app.signal_processing.waveform_display import build_display_waveform


def test_display_waveform_includes_window_seconds():
    x = np.asarray(DemoSyntheticSource(mode="alpha").generate(12, seed=1))
    wf = build_display_waveform(x, seconds=12.0, max_points=200, fs=500)
    assert wf.get("window_seconds") == 12.0
    assert "tick_us" in wf
    assert abs(wf["time_s"][-1]) < 0.05


def test_blink_edge_on_synthetic_spike():
    fs = 500
    x = np.asarray(DemoSyntheticSource(mode="blink").generate(2.2, seed=1))
    state, prev = compute_control_snapshot(x, fs, False, None, False)
    assert state.blink_active and state.blink_edge
    state2, prev2 = compute_control_snapshot(x, fs, False, None, prev)
    assert state2.blink_active and not state2.blink_edge
    assert prev2