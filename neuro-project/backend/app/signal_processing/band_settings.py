"""Which EEG bands are active for filtering, relative power, and UI."""

from __future__ import annotations

from typing import Dict, Set, Tuple

from backend.app.config import config

ALL_BAND_KEYS = ("delta", "theta", "alpha", "beta", "gamma")

_enabled: Set[str] = set(ALL_BAND_KEYS)


def get_enabled_bands() -> Set[str]:
    return set(_enabled)


def set_enabled_bands(names: list[str]) -> Set[str]:
    global _enabled
    cleaned = {n for n in names if n in ALL_BAND_KEYS}
    if not cleaned:
        raise ValueError("At least one band must remain enabled")
    _enabled = cleaned
    return set(_enabled)


def band_definition_map() -> Dict[str, Tuple[float, float]]:
    return {
        "delta": config.delta_band,
        "theta": config.theta_band,
        "alpha": config.alpha_band,
        "beta": config.beta_band,
        "gamma": config.gamma_band,
    }


def merged_passband_hz() -> Tuple[float, float]:
    defs = band_definition_map()
    enabled = get_enabled_bands()
    lows = [defs[k][0] for k in enabled if k in defs]
    highs = [defs[k][1] for k in enabled if k in defs]
    if not lows:
        return config.spectrum_min_hz, config.spectrum_max_hz
    return min(lows), max(highs)