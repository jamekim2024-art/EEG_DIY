"""ML schemas."""

from __future__ import annotations

from typing import Dict, List

FEATURE_SCHEMA_VERSION = 3

FEATURE_COLUMNS = [
    "delta_relative",
    "theta_relative",
    "alpha_relative",
    "beta_relative",
    "gamma_relative",
    "log_total_power",
    "log_alpha_beta",
    "log_theta_beta",
    "log_alpha_theta",
    "spectral_entropy",
    "spectral_edge_95",
    "dominant_frequency",
    "alpha_peak_frequency",
    "hjorth_mobility",
    "hjorth_complexity",
    "eog_peak_ratio",
    "eog_kurtosis",
    "eog_slope_ratio",
]

CLASS_LABELS = ["EYES_OPEN", "EYES_CLOSED", "REST", "BLINK"]
