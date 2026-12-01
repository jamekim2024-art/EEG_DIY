"""Artifact detection on the raw ADC trace.

The trace arrives as absolute ADC volts riding on the AD8232 mid-rail bias
(~1.65 V), so every test below works on the AC part of the signal relative to
the window's own noise floor. (Earlier versions compared raw volts with fixed
thresholds, so the 1.65 V bias alone flagged every window as "movement" and
blinks were never detected.)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np
from scipy import signal

from backend.app.config import config

ADC_RAIL_LOW_V = 0.02
ADC_RAIL_HIGH_V = 3.25
CLIP_FRACTION = 0.005  # >0.5 % of samples pinned at a rail

BLINK_BAND_HZ = (0.5, 6.0)  # blinks are slow, large EOG deflections
BLINK_SIGMA_K = 6.0  # excursion must exceed k * robust noise sigma
BLINK_MIN_ABS_V = 40e-6  # ignore tiny excursions on a very quiet trace
BLINK_MIN_S = 0.05
BLINK_MAX_S = 0.6
BLINK_RECENT_S = 2.0  # only report blinks from the most recent seconds
MERGE_GAP_S = 0.05


@dataclass
class ArtifactResult:
    detected: bool
    artifact_type: str  # none, lead_off, clipping, movement, blink_candidate, unknown
    blink_count: int = 0


def _robust_sigma(y: np.ndarray) -> float:
    med = float(np.median(y))
    return 1.4826 * float(np.median(np.abs(y - med)))


def _excursion_runs(mask: np.ndarray, merge_gap: int) -> list[tuple[int, int]]:
    """Contiguous True runs as (start, end_exclusive), merging short gaps."""
    if not mask.any():
        return []
    padded = np.concatenate(([False], mask, [False]))
    edges = np.flatnonzero(np.diff(padded.astype(np.int8)))
    runs = list(zip(edges[::2], edges[1::2]))
    merged: list[tuple[int, int]] = [runs[0]]
    for s, e in runs[1:]:
        ps, pe = merged[-1]
        if s - pe <= merge_gap:
            merged[-1] = (ps, e)
        else:
            merged.append((s, e))
    return merged


def detect_artifacts(
    x: np.ndarray,
    lead_off: bool = False,
    fs: Optional[float] = None,
) -> ArtifactResult:
    if lead_off:
        return ArtifactResult(True, "lead_off")
    x = np.asarray(x, dtype=float)
    if x.size == 0:
        return ArtifactResult(True, "unknown")

    fs = fs if fs and fs > 1.0 else config.sampling_rate

    railed = (x <= ADC_RAIL_LOW_V) | (x >= ADC_RAIL_HIGH_V)
    if float(np.mean(railed)) > CLIP_FRACTION:
        return ArtifactResult(True, "clipping")

    # Need ~1 s of data for the slow band filter to be meaningful.
    if x.size < int(fs):
        return ArtifactResult(False, "none")

    # Remove the ADC mid-rail bias. Slow drift is handled by the robust sigma
    # (a ramp widens it) and by the 0.5 Hz high-pass in the blink band.
    ac = x - float(np.median(x))
    hi = min(BLINK_BAND_HZ[1], 0.45 * fs)
    merge_gap = int(MERGE_GAP_S * fs)
    recent_start = x.size - int(BLINK_RECENT_S * fs)

    def recent_runs(y: np.ndarray) -> list[float]:
        thr = max(BLINK_SIGMA_K * _robust_sigma(y), BLINK_MIN_ABS_V)
        return [
            (e - s) / fs
            for s, e in _excursion_runs(np.abs(y - np.median(y)) > thr, merge_gap)
            if e > recent_start
        ]

    # Movement / electrode pop: a large offset that persists (seen without high-pass,
    # because a 0.5 Hz high-pass turns a step into two short blink-like spikes).
    lp = signal.sosfiltfilt(signal.butter(2, hi, btype="lowpass", fs=fs, output="sos"), ac)
    long_excursion = any(d > BLINK_MAX_S for d in recent_runs(lp))

    # Blinks: short (50–600 ms) large deflections in the 0.5–6 Hz EOG band.
    bp = signal.sosfiltfilt(
        signal.butter(2, [BLINK_BAND_HZ[0], hi], btype="bandpass", fs=fs, output="sos"), ac
    )
    blinks = sum(1 for d in recent_runs(bp) if BLINK_MIN_S <= d <= BLINK_MAX_S)

    if long_excursion:
        return ArtifactResult(True, "movement")
    if blinks:
        return ArtifactResult(True, "blink_candidate", blinks)
    return ArtifactResult(False, "none")


def artifact_to_dict(result: ArtifactResult) -> Dict:
    return {
        "detected": result.detected,
        "type": result.artifact_type,
        "blink_count": result.blink_count,
    }
