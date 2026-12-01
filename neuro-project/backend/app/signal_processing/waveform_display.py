"""Decimate waveforms for WebSocket UI payloads."""

from __future__ import annotations

from typing import Dict, List

import numpy as np

from backend.app.config import config


def _minmax_indices(series: np.ndarray, buckets: int) -> np.ndarray:
    """Per bucket keep the min and max sample (in time order).

    Plain every-Nth-sample picking at ~75 points/s aliases beta/gamma and skips
    short blinks; min/max keeps the true envelope and every peak.
    """
    n = series.size
    edges = np.linspace(0, n, buckets + 1, dtype=int)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        if b <= a:
            continue
        seg = series[a:b]
        i_min = a + int(np.argmin(seg))
        i_max = a + int(np.argmax(seg))
        out.extend(sorted({i_min, i_max}))
    return np.asarray(out, dtype=int)


def _payload(raw: np.ndarray, filtered: np.ndarray, time_s: np.ndarray, fs: float) -> Dict[str, object]:
    return {
        "raw": np.round(raw, 3).tolist(),
        "filtered": np.round(filtered, 3).tolist(),
        "time_s": np.round(time_s, 4).tolist(),
        "sample_rate": fs,
        "units": "µV",
        "y_center": 0,
    }


def decimate_series(
    raw: np.ndarray,
    filtered: np.ndarray,
    fs: float,
    max_points: int = 600,
) -> Dict[str, object]:
    n = int(raw.size)
    if n == 0:
        return _payload(np.array([]), np.array([]), np.array([]), fs)
    if n <= max_points:
        return _payload(raw, filtered, np.arange(n) / fs, fs)
    # Bucket on the filtered trace (what the user normally views) so its peaks survive.
    idx = _minmax_indices(filtered if filtered.size == n else raw, max(1, max_points // 2))
    return _payload(raw[idx], filtered[idx], idx / fs, fs)


def build_display_waveform(
    voltages: np.ndarray,
    seconds: float = 8.0,
    max_points: int = 600,
    fs: float | None = None,
) -> Dict[str, object]:
    from backend.app.signal_processing.filters import preprocess_signal

    fs = fs if fs and fs > 1.0 else config.sampling_rate
    n = int(seconds * fs)
    if voltages.size == 0:
        return decimate_series(np.array([], dtype=float), np.array([], dtype=float), fs, max_points)
    tail = voltages[-n:] if voltages.size > n else voltages
    raw_v = tail.astype(float)
    baseline = float(np.median(raw_v))
    ac_v = raw_v - baseline
    raw_uv = ac_v * 1e6
    min_zero_phase = max(64, int(fs * 1.0))
    filtered_v = preprocess_signal(
        raw_v,
        realtime=raw_v.size < min_zero_phase,
        fs=fs,
    )
    filtered_uv = filtered_v * 1e6
    if float(np.ptp(raw_uv)) < 1.0 and float(np.ptp(filtered_uv)) >= 1.0:
        raw_uv = filtered_uv.copy()
    return decimate_series(raw_uv, filtered_uv, fs, max_points)