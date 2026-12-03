"""Fast game inputs from the last ~0.5 s of buffer (lower latency than the ML window)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np

from backend.app.config import config
from backend.app.signal_processing.artifacts import detect_artifacts
from backend.app.signal_processing.band_power import calculate_band_powers
from backend.app.signal_processing.psd import calculate_psd
from backend.app.signal_processing.filters import preprocess_signal


@dataclass
class ControlState:
    blink_edge: bool
    blink_active: bool
    eyes_closed: bool
    prediction: str


def compute_control_snapshot(
    voltages: np.ndarray,
    fs: float,
    lead_off: bool,
    classifier_prediction: Optional[str],
    prev_blink_active: bool,
) -> tuple[ControlState, bool]:
    """Return control flags and updated prev_blink_active."""
    if voltages.size < int(fs * 0.15):
        eyes = classifier_prediction == "EYES_CLOSED"
        return (
            ControlState(
                blink_edge=False,
                blink_active=False,
                eyes_closed=eyes,
                prediction=classifier_prediction or "",
            ),
            False,
        )
    raw = voltages.astype(float)
    art = detect_artifacts(raw, lead_off=lead_off, fs=fs)
    blink_active = art.artifact_type == "blink_candidate"
    blink_edge = blink_active and not prev_blink_active

    eyes_closed = False
    x = np.asarray([], dtype=float)
    if classifier_prediction == "EYES_CLOSED":
        eyes_closed = True
    else:
        eyes_n = min(raw.size, max(int(fs * 0.55), int(fs * 0.25)))
        eyes_raw = raw[-eyes_n:]
        x = preprocess_signal(eyes_raw, realtime=True, fs=fs)
    if not eyes_closed and x.size >= int(fs * 0.25):
        freqs, psd = calculate_psd(x, fs=fs)
        bands = calculate_band_powers(freqs, psd)
        alpha = float(bands["alpha"]["relative"])
        beta = float(bands["beta"]["relative"])
        eyes_closed = alpha > 0.38 and alpha > beta * 1.15

    return (
        ControlState(
            blink_edge=blink_edge,
            blink_active=blink_active,
            eyes_closed=eyes_closed,
            prediction=classifier_prediction or "",
        ),
        blink_active,
    )


def control_to_dict(state: ControlState) -> Dict[str, object]:
    return {
        "blink_edge": state.blink_edge,
        "blink_active": state.blink_active,
        "eyes_closed": state.eyes_closed,
        "prediction": state.prediction,
    }