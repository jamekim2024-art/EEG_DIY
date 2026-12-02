import numpy as np
import pytest

from backend.app.acquisition.demo_source import DemoSyntheticSource
from backend.app.ml.inference import InferenceEngine
from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.waveform_display import decimate_series

BANDS = ("delta", "theta", "alpha", "beta", "gamma")


def _relative(mode: str) -> dict:
    x = np.asarray(DemoSyntheticSource(mode=mode).generate(12, seed=3))[-3000:]
    r = InferenceEngine().predict_window(x, 0, detect_artifacts(x, fs=500), False, 500)
    return {k: r["bands"][k]["relative"] for k in BANDS}


@pytest.mark.parametrize("mode", ["alpha", "beta", "gamma", "theta", "delta"])
def test_demo_mode_dominant_band_without_saturating(mode):
    rel = _relative(mode)
    assert max(rel, key=rel.get) == mode
    # Regression: pure-sine demo used to show one band at ~100 % and the rest at 0.
    assert rel[mode] < 0.97
    assert sum(1 for k in BANDS if rel[k] > 0.01) >= 3


def test_envelope_keeps_short_peak():
    fs = 500
    n = 4000
    sig = np.zeros(n)
    sig[1234] = 300.0  # single-sample spike must survive in the envelope
    out = decimate_series(sig, sig, fs, max_points=600)
    assert max(out["envelope_max"]) == pytest.approx(300.0)
    assert len(out["filtered"]) <= 600
    assert out["time_s"] == sorted(out["time_s"])
    assert out["time_s"][-1] == pytest.approx(0.0, abs=0.01)


def test_bands_status_live_and_held():
    from types import SimpleNamespace

    from backend.app.service import NeuroRuntime

    rt = NeuroRuntime()
    payload = {"bands": {k: {"absolute": 1.0, "relative": 0.2} for k in BANDS}, "bands_reliable": True}
    live = rt._finalize_analysis_payload(payload)
    assert live["bands_status"] == "live"
    assert live["bands"]["alpha"]["relative"] == pytest.approx(0.2)
    rt.source = SimpleNamespace(stats=SimpleNamespace(fallback_mode=True), connected=True)
    still_live = rt._finalize_analysis_payload(payload)
    assert still_live["bands_status"] == "live"
    assert still_live["bands"]["alpha"]["relative"] == pytest.approx(0.2)
    rt.source = None
    assert rt._finalize_analysis_payload({"bands": {}, "bands_reliable": False})["bands_status"] == "held"
