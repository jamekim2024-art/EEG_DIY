"""Decimate waveforms for WebSocket UI payloads."""

from __future__ import annotations

from typing import Dict, List

import numpy as np

from backend.app.config import config


def decimate_series(
    raw: np.ndarray,
    filtered: np.ndarray,
    fs: float,
    max_points: int = 600,
) -> Dict[str, object]:
    n = int(raw.size)
    if n == 0:
        return {
            "raw": [],
            "filtered": [],
            "time_s": [],
            "sample_rate": fs,
        }
    if n <= max_points:
        time_s = [i / fs for i in range(n)]
        return {
            "raw": raw.tolist(),
            "filtered": filtered.tolist(),
            "time_s": time_s,
            "sample_rate": fs,
        }
    idx = np.linspace(0, n - 1, max_points, dtype=int)
    return {
        "raw": raw[idx].tolist(),
        "filtered": filtered[idx].tolist(),
        "time_s": (idx / fs).tolist(),
        "sample_rate": fs,
    }


def build_display_waveform(
    voltages: np.ndarray,
    seconds: float = 8.0,
    max_points: int = 600,
    realtime: bool = True,
) -> Dict[str, object]:
    from backend.app.signal_processing.filters import preprocess_signal

    fs = config.sampling_rate
    n = int(seconds * fs)
    if voltages.size == 0:
        return decimate_series(np.array([], dtype=float), np.array([], dtype=float), fs, max_points)
    tail = voltages[-n:] if voltages.size > n else voltages
    raw = tail.astype(float)
    filtered = preprocess_signal(raw, realtime=realtime)
    return decimate_series(raw, filtered, fs, max_points)