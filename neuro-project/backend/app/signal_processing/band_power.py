"""Band power integration from PSD."""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np

from backend.app.config import config
from backend.app.signal_processing.band_settings import ALL_BAND_KEYS, band_definition_map, get_enabled_bands


def _band_power(freqs: np.ndarray, psd: np.ndarray, band: Tuple[float, float]) -> float:
    if freqs.size == 0:
        return 0.0
    lo, hi = band
    hi = min(hi, config.spectrum_max_hz)
    mask = (freqs >= lo) & (freqs < hi)
    if not np.any(mask):
        return 0.0
    return float(np.trapezoid(psd[mask], freqs[mask]))


def calculate_band_powers(
    freqs: np.ndarray, psd: np.ndarray
) -> Dict[str, Dict[str, float]]:
    defs = band_definition_map()
    enabled = get_enabled_bands()
    absolute = {k: _band_power(freqs, psd, defs[k]) for k in ALL_BAND_KEYS}
    total_enabled = sum(absolute[k] for k in enabled)
    if total_enabled <= 1e-12:
        relative = {k: 0.0 for k in ALL_BAND_KEYS}
    else:
        relative = {k: (absolute[k] / total_enabled if k in enabled else 0.0) for k in ALL_BAND_KEYS}

    out: Dict[str, Dict[str, float]] = {}
    for k in ALL_BAND_KEYS:
        out[k] = {"absolute": absolute[k], "relative": relative[k]}
    out["total"] = {
        "absolute": total_enabled if total_enabled > 0 else _band_power(
            freqs, psd, (config.spectrum_min_hz, config.spectrum_max_hz)
        ),
        "relative": 1.0 if total_enabled > 0 else 0.0,
    }
    return out