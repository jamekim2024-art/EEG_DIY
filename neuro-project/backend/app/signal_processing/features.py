"""Windowed feature extraction for the state classifier.

The same function runs at training time (on recorded windows) and live (on the
latest window), so it must not depend on anything that changes at runtime:

* fixed 0.5–45 Hz band-pass + mains notch (not the user's band toggles),
* fixed band edges for all five bands (relative power over all of them),
* zero-phase filtering in both places (no causal-filter start-up transient).

Features are mostly scale-free (relative powers, log ratios, shape measures)
because electrode contact changes the signal amplitude between sessions.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Dict

import numpy as np
from scipy import signal

from backend.app.config import config

ML_BANDS = (
    ("delta", 0.5, 4.0),
    ("theta", 4.0, 8.0),
    ("alpha", 8.0, 13.0),
    ("beta", 13.0, 30.0),
    ("gamma", 30.0, 45.0),
)
EPS = 1e-30


def window_sample_count(fs: float | None = None) -> int:
    return int(config.ml_window_seconds * (fs or config.sampling_rate))


def window_step_count(fs: float | None = None) -> int:
    return max(1, int(config.ml_window_step_seconds * (fs or config.sampling_rate)))


@lru_cache(maxsize=8)
def _filters(fs: float):
    hi = min(45.0, 0.45 * fs)
    band = signal.butter(4, [0.5, hi], btype="bandpass", fs=fs, output="sos")
    eog = signal.butter(2, [0.5, min(6.0, 0.45 * fs)], btype="bandpass", fs=fs, output="sos")
    notch = None
    if config.use_notch and config.mains_frequency < 0.5 * fs:
        b, a = signal.iirnotch(config.mains_frequency, 30.0, fs=fs)
        notch = signal.tf2sos(b, a)
    return band, eog, notch


def _band_power(freqs: np.ndarray, psd: np.ndarray, lo: float, hi: float) -> float:
    mask = (freqs >= lo) & (freqs < hi)
    if not mask.any():
        return 0.0
    return float(np.trapezoid(psd[mask], freqs[mask]))


def _robust_sigma(y: np.ndarray) -> float:
    return 1.4826 * float(np.median(np.abs(y - np.median(y)))) + 1e-12


def extract_features(x: np.ndarray, realtime: bool = True, fs: float | None = None) -> Dict[str, float]:
    """Feature dict for one window of raw ADC volts. ``realtime`` is accepted for
    backwards compatibility and ignored (train and live use identical processing)."""
    fs = float(fs) if fs and fs > 1.0 else float(config.sampling_rate)
    x = np.asarray(x, dtype=float)
    if x.size < max(64, window_sample_count(fs) // 2):
        return {}

    band_sos, eog_sos, notch_sos = _filters(fs)
    ac = x - float(np.median(x))
    y = ac
    if notch_sos is not None:
        y = signal.sosfiltfilt(notch_sos, y)
    y = signal.sosfiltfilt(band_sos, y)

    nperseg = min(y.size, int(fs))  # 1 Hz resolution, several averaged segments
    freqs, psd = signal.welch(y, fs=fs, nperseg=nperseg, noverlap=nperseg // 2, window="hann")
    keep = (freqs >= 0.5) & (freqs <= 45.0)
    freqs, psd = freqs[keep], psd[keep]

    powers = {name: _band_power(freqs, psd, lo, hi) for name, lo, hi in ML_BANDS}
    total = sum(powers.values()) + EPS
    rel = {k: v / total for k, v in powers.items()}

    psd_n = psd / (psd.sum() + EPS)
    entropy = float(-(psd_n * np.log(psd_n + EPS)).sum() / np.log(max(2, psd_n.size)))
    cum = np.cumsum(psd_n)
    edge95 = float(freqs[min(int(np.searchsorted(cum, 0.95)), freqs.size - 1)]) if freqs.size else 0.0
    dom = float(freqs[int(np.argmax(psd))]) if psd.size else 0.0
    a_mask = (freqs >= 7.0) & (freqs <= 14.0)
    alpha_peak = float(freqs[a_mask][int(np.argmax(psd[a_mask]))]) if a_mask.any() else 0.0

    # Hjorth parameters (signal shape, amplitude-free)
    dy = np.diff(y)
    ddy = np.diff(dy)
    var0 = float(np.var(y)) + EPS
    var1 = float(np.var(dy)) + EPS
    var2 = float(np.var(ddy)) + EPS
    mobility = float(np.sqrt(var1 / var0))
    complexity = float(np.sqrt(var2 / var1) / mobility)

    # Blink / EOG: big slow deflections relative to the window's own noise level
    eog = signal.sosfiltfilt(eog_sos, ac)
    sigma = _robust_sigma(y)
    eog_peak = float(np.max(np.abs(eog - np.median(eog))))
    eog_centered = eog - eog.mean()
    eog_kurt = float(np.mean(eog_centered**4) / (np.var(eog_centered) ** 2 + EPS))
    slope = float(np.max(np.abs(np.diff(eog)))) * fs

    return {
        "delta_relative": rel["delta"],
        "theta_relative": rel["theta"],
        "alpha_relative": rel["alpha"],
        "beta_relative": rel["beta"],
        "gamma_relative": rel["gamma"],
        "log_total_power": float(np.log10(total * 1e12 + 1e-6)),  # µV²
        "log_alpha_beta": float(np.log10((powers["alpha"] + EPS) / (powers["beta"] + EPS))),
        "log_theta_beta": float(np.log10((powers["theta"] + EPS) / (powers["beta"] + EPS))),
        "log_alpha_theta": float(np.log10((powers["alpha"] + EPS) / (powers["theta"] + EPS))),
        "spectral_entropy": entropy,
        "spectral_edge_95": edge95,
        "dominant_frequency": dom,
        "alpha_peak_frequency": alpha_peak,
        "hjorth_mobility": mobility,
        "hjorth_complexity": complexity,
        "eog_peak_ratio": float(np.log10(eog_peak / sigma + 1e-6)),
        "eog_kurtosis": float(np.log10(eog_kurt + 1e-6)),
        "eog_slope_ratio": float(np.log10(slope / (sigma * fs) + 1e-6)),
    }
