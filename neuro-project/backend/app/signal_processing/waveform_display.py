"""Decimate waveforms for WebSocket UI payloads.

The plotted line is anti-aliased and evenly spaced so it reads as a trace.
A min/max envelope is sent alongside it so short blinks are not averaged away.
Times are seconds relative to the newest sample (0 = now).
"""

from __future__ import annotations

from typing import Dict

import numpy as np
from scipy import signal

from backend.app.config import config

DISPLAY_LOWPASS_HZ = 40.0


def _display_trace(series: np.ndarray, fs: float) -> np.ndarray:
    """Low-pass before decimation so beta/gamma do not alias into the line."""
    y = np.asarray(series, dtype=float)
    if y.size < 32 or fs <= DISPLAY_LOWPASS_HZ * 2.2:
        return y
    cutoff = min(DISPLAY_LOWPASS_HZ, 0.45 * fs)
    sos = signal.butter(2, cutoff, btype="low", fs=fs, output="sos")
    try:
        return signal.sosfiltfilt(sos, y)
    except ValueError:
        return y


def _bins(n: int, buckets: int) -> list[tuple[int, int]]:
    edges = np.linspace(0, n, buckets + 1, dtype=int)
    return [(int(a), int(b)) for a, b in zip(edges[:-1], edges[1:]) if b > a]


def _payload(
    raw: np.ndarray,
    filtered: np.ndarray,
    env_min: np.ndarray,
    env_max: np.ndarray,
    time_s: np.ndarray,
    fs: float,
) -> Dict[str, object]:
    return {
        "raw": np.round(raw, 2).tolist(),
        "filtered": np.round(filtered, 2).tolist(),
        "envelope_min": np.round(env_min, 2).tolist(),
        "envelope_max": np.round(env_max, 2).tolist(),
        "time_s": np.round(time_s, 3).tolist(),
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
        empty = np.array([])
        return _payload(empty, empty, empty, empty, empty, fs)

    view = filtered if filtered.size == n else raw
    line_src = _display_trace(view, fs)
    buckets = n if n <= max_points else max(8, max_points)
    bins = _bins(n, buckets)
    raw_out = []
    line_out = []
    env_lo = []
    env_hi = []
    times = []
    last = max(n - 1, 1)
    for a, b in bins:
        seg_raw = raw[a:b]
        seg_view = view[a:b]
        seg_line = line_src[a:b]
        # Even sample of the smoothed line (bin mean) — not a min/max zigzag.
        raw_out.append(float(np.mean(seg_raw)))
        line_out.append(float(np.mean(seg_line)))
        env_lo.append(float(np.min(seg_view)))
        env_hi.append(float(np.max(seg_view)))
        times.append((b - 1 - last) / fs)
    return _payload(
        np.asarray(raw_out),
        np.asarray(line_out),
        np.asarray(env_lo),
        np.asarray(env_hi),
        np.asarray(times),
        fs,
    )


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
    ac_v = raw_v - float(np.median(raw_v))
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
