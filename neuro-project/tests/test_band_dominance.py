import numpy as np

from backend.app.config import config
from backend.app.signal_processing.band_power import calculate_band_powers
from backend.app.signal_processing.filters import preprocess_signal
from backend.app.signal_processing.psd import calculate_psd


def _sine(hz: float, seconds: float = 6.0, fs: float | None = None) -> np.ndarray:
    fs = fs or config.sampling_rate
    t = np.arange(0, seconds, 1 / fs)
    return np.sin(2 * np.pi * hz * t)


def _bands_for_tone(hz: float) -> dict:
    x = _sine(hz, seconds=6.0)
    y = preprocess_signal(x, realtime=False)
    freqs, psd = calculate_psd(y, fs=config.sampling_rate)
    return calculate_band_powers(freqs, psd)


def test_2hz_delta_dominates():
    bands = _bands_for_tone(2.0)
    assert bands["delta"]["absolute"] > bands["theta"]["absolute"]


def test_6hz_theta_dominates():
    bands = _bands_for_tone(6.0)
    assert bands["theta"]["absolute"] > bands["delta"]["absolute"]
    assert bands["theta"]["absolute"] > bands["alpha"]["absolute"]


def test_10hz_alpha_dominates():
    bands = _bands_for_tone(10.0)
    assert bands["alpha"]["absolute"] > bands["beta"]["absolute"]
    assert bands["alpha"]["absolute"] > bands["gamma"]["absolute"]


def test_20hz_beta_dominates():
    bands = _bands_for_tone(20.0)
    assert bands["beta"]["absolute"] > bands["alpha"]["absolute"]
    assert bands["beta"]["absolute"] > bands["gamma"]["absolute"]


def test_35hz_gamma_dominates():
    bands = _bands_for_tone(35.0)
    assert bands["gamma"]["absolute"] > bands["beta"]["absolute"]
    assert bands["gamma"]["absolute"] > bands["alpha"]["absolute"]


def test_mixture_10_and_20():
    x = _sine(10.0) + _sine(20.0)
    y = preprocess_signal(x, realtime=False)
    freqs, psd = calculate_psd(y, fs=config.sampling_rate)
    bands = calculate_band_powers(freqs, psd)
    assert bands["alpha"]["absolute"] > 0
    assert bands["beta"]["absolute"] > 0


def test_psd_peak_near_injected_tone():
    tone_hz = 10.0
    x = _sine(tone_hz, seconds=6.0)
    y = preprocess_signal(x, realtime=False)
    freqs, psd = calculate_psd(y, fs=config.sampling_rate)
    assert freqs.size > 0
    peak_hz = float(freqs[int(np.argmax(psd))])
    assert abs(peak_hz - tone_hz) <= 0.5